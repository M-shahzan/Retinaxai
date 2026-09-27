"""RetinaXAI Weakly-Supervised Lesion Localization Module.

Implements advanced Grad-CAM++ algorithms and multi-layer feature fusion
to localize fine-grained retinal lesions (e.g. microaneurysms, hemorrhages,
hard/soft exudates) from the trained MultiTaskEfficientNet classifier.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# Ensure project root is on sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from src.model import MultiTaskEfficientNet, MultiTaskHeadWrapper


class GradCAMPlusPlus:
    """Grad-CAM++ (Chattopadhay et al., 2018) implementation with hook-based gradient extraction.

    Grad-CAM++ addresses key limitations of standard Grad-CAM:
    1. Multiple occurrences: Standard Grad-CAM averages gradients uniformly across
       the feature map via GAP, which dilutes weights when multiple distinct lesions
       appear in different retinal quadrants. Grad-CAM++ uses a pixel-wise weighted
       combination of positive gradients.
    2. Precise localization: Higher-order derivatives (2nd and 3rd order) weight each
       spatial location individually according to its non-linear contribution to the score.
    """

    def __init__(self, model: nn.Module, target_layer: nn.Module) -> None:
        """Initialize Grad-CAM++ hooks.

        Args:
            model: PyTorch model (e.g. MultiTaskHeadWrapper or nn.Module).
            target_layer: Target convolutional layer to extract feature maps and gradients from.
        """
        self.model = model
        self.target_layer = target_layer
        self.activations: Optional[torch.Tensor] = None
        self.gradients: Optional[torch.Tensor] = None
        self.hook_handles: List[Any] = []
        self._register_hooks()

    def _register_hooks(self) -> None:
        """Register forward and backward hooks on target convolutional layer."""
        def forward_hook(module: nn.Module, input: Any, output: torch.Tensor) -> None:
            # Capture feature activations A^k: shape (B, C, H, W)
            self.activations = output.detach()

        def backward_hook(module: nn.Module, grad_input: Any, grad_output: Tuple[torch.Tensor, ...]) -> None:
            # Capture output gradients dY/dA^k: shape (B, C, H, W)
            self.gradients = grad_output[0].detach()

        h_fwd = self.target_layer.register_forward_hook(forward_hook)
        h_bwd = self.target_layer.register_full_backward_hook(backward_hook)
        self.hook_handles = [h_fwd, h_bwd]

    def remove_hooks(self) -> None:
        """Clean up hook handles to prevent memory leaks."""
        for handle in self.hook_handles:
            handle.remove()
        self.hook_handles = []

    def __call__(
        self,
        input_tensor: torch.Tensor,
        target_class: Optional[int] = None,
    ) -> np.ndarray:
        """Compute Grad-CAM++ heatmap for the input tensor and target class.

        Args:
            input_tensor: Input image tensor of shape (1, 3, H, W).
            target_class: Target class index. If None, highest predicted class is used.

        Returns:
            Normalized 2D float heatmap in range [0, 1] with shape (H_feat, W_feat).
        """
        self.model.eval()
        self.model.zero_grad()

        # Forward pass
        output = self.model(input_tensor)  # (1, num_classes)
        if target_class is None:
            target_class = int(output.argmax(dim=-1).item())

        score = output[0, target_class]
        score.backward(retain_graph=True)

        if self.activations is None or self.gradients is None:
            raise RuntimeError("Failed to capture activations or gradients. Ensure layer hook executed.")

        # A^k: Feature maps of shape (1, C, H, W)
        # g^k = dY^c / dA^k: Gradients of shape (1, C, H, W)
        A = self.activations
        g = self.gradients

        # -------------------------------------------------------------------------
        # Grad-CAM++ Weight Computation Formula:
        #
        # In Vanilla Grad-CAM:
        #   w_k^c = (1 / Z) * sum_{i,j} (dY^c / dA_{i,j}^k)
        #   -> Problem: Standard average pooling gives uniform weight to all pixels,
        #      washing out multiple separate lesion instances and small punctate spots.
        #
        # In Grad-CAM++:
        #   w_k^c = sum_{i,j} alpha_{i,j}^{kc} * ReLU(dY^c / dA_{i,j}^k)
        #   where alpha_{i,j}^{kc} is a spatial weight derived from 2nd and 3rd order derivatives:
        #   alpha_{i,j}^{kc} = (g^2) / [ 2*(g^2) + sum_{a,b}(A_{a,b} * g^3) + eps ]
        # -------------------------------------------------------------------------

        # Step 1: 1st, 2nd, and 3rd powers of first-order gradients
        # Non-zero gradient elements represent active directional evidence for target class.
        g_2 = torch.pow(g, 2)
        g_3 = torch.pow(g, 3)

        # Step 2: Spatial denominator sum: sum_{a,b} A_{a,b}^k * (g_{a,b}^k)^3
        # This penalizes/normalizes channels where huge activations overwhelm smaller, sharp activations.
        spatial_sum = torch.sum(A * g_3, dim=(2, 3), keepdim=True)

        # Step 3: Compute spatial weighting alpha_{i,j}^{kc}
        # A small epsilon (1e-7) prevents division by zero in zero-gradient or flat regions.
        eps = 1e-7
        denom = 2.0 * g_2 + spatial_sum
        denom = torch.where(denom != 0.0, denom, torch.full_like(denom, eps))
        alpha = g_2 / denom

        # Step 4: Alpha-weighted positive gradient accumulation
        # In Vanilla Grad-CAM, negative gradients are averaged in during GAP unless filtered after.
        # Grad-CAM++ applies ReLU directly to gradients to isolate exclusively POSITIVE evidence.
        positive_gradients = F.relu(g)
        weights = torch.sum(alpha * positive_gradients, dim=(2, 3), keepdim=True)  # (1, C, 1, 1)

        # Step 5: Linear combination of feature maps weighted by w_k^c
        cam = torch.sum(weights * A, dim=1, keepdim=True)  # (1, 1, H, W)
        cam = F.relu(cam)  # Discard negative contributions

        # Normalize CAM to [0, 1]
        cam = cam.squeeze().cpu().numpy()
        cam_min, cam_max = np.min(cam), np.max(cam)
        if cam_max - cam_min > 1e-8:
            cam = (cam - cam_min) / (cam_max - cam_min)
        else:
            cam = np.zeros_like(cam)

        return cam


def grad_cam_plusplus(
    model: nn.Module,
    target_layer: Union[nn.Module, List[nn.Module]],
    input_tensor: torch.Tensor,
    target_class: Optional[int] = None,
) -> np.ndarray:
    """Drop-in functional Grad-CAM++ generator.

    Args:
        model: PyTorch model or task head wrapper (e.g. MultiTaskHeadWrapper).
        target_layer: Target conv layer (or list containing the layer) to hook.
        input_tensor: (1, 3, H, W) normalized image tensor.
        target_class: Target class index. If None, uses model's argmax prediction.

    Returns:
        2D numpy array heatmap float in range [0, 1].
    """
    layer = target_layer[0] if isinstance(target_layer, (list, tuple)) else target_layer
    cam_engine = GradCAMPlusPlus(model=model, target_layer=layer)
    try:
        heatmap = cam_engine(input_tensor=input_tensor, target_class=target_class)
    finally:
        cam_engine.remove_hooks()
    return heatmap


def get_multiscale_target_layers(model: nn.Module) -> List[Tuple[str, nn.Module]]:
    """Extract multi-scale convolutional layers across different depths of the EfficientNet backbone.

    Depth Stages Extracted:
    1. Early Stage (e.g. Block 2): Low-level spatial resolution (~64x64 for 512x512 input),
       capturing microvascular details, tiny punctate microaneurysms, and fine lesion edges.
    2. Mid Stage (e.g. Block 4): Mid-level feature representations (~32x32), capturing
       exudate clusters, blot hemorrhages, and focal edema patches.
    3. Deep Stage (conv_head): Semantic context (~16x16), provides global class discrimination
       and suppresses false-positive vascular artifacts.

    Args:
        model: MultiTaskEfficientNet or MultiTaskHeadWrapper instance.

    Returns:
        List of tuples: (stage_name, layer_module).
    """
    # Unwrap MultiTaskHeadWrapper if passed
    underlying_model = model.model if hasattr(model, "model") else model
    backbone = underlying_model.backbone if hasattr(underlying_model, "backbone") else underlying_model

    layers: List[Tuple[str, nn.Module]] = []

    if hasattr(backbone, "blocks") and len(backbone.blocks) >= 6:
        # Block 2 (Stage 3): Early-mid resolution
        layers.append(("early_stage", backbone.blocks[2][-1]))
        # Block 4 (Stage 5): Mid-deep resolution
        layers.append(("mid_stage", backbone.blocks[4][-1]))
    elif hasattr(backbone, "blocks") and len(backbone.blocks) >= 3:
        layers.append(("early_stage", backbone.blocks[0][-1]))
        layers.append(("mid_stage", backbone.blocks[len(backbone.blocks) // 2][-1]))

    # Final deepest conv layer
    if hasattr(backbone, "conv_head"):
        layers.append(("deep_stage", backbone.conv_head))
    elif hasattr(backbone, "act2"):
        layers.append(("deep_stage", backbone.act2))
    elif hasattr(backbone, "blocks"):
        layers.append(("deep_stage", backbone.blocks[-1][-1]))
    else:
        # Fallback to last conv module
        convs = [m for m in backbone.modules() if isinstance(m, nn.Conv2d)]
        if convs:
            layers.append(("deep_stage", convs[-1]))

    return layers


def fuse_multiscale_cams(
    cam_maps: List[np.ndarray],
    target_size: Tuple[int, int],
    layer_weights: Optional[List[float]] = None,
) -> np.ndarray:
    """Fuse multi-scale Grad-CAM++ activation maps into a single high-resolution lesion map.

    Fusion Choice & Rationale:
    -------------------------
    1. Bilinear Upsampling to Unified Spatial Grid (target_size: H x W):
       Each raw CAM has a different spatial resolution (e.g., 64x64, 32x32, 16x16).
       We bilinearly interpolate all CAMs up to the full image dimensions (H, W).

    2. Normalized Weighted Linear Combination:
       - Deep layer (weight ~0.50): Provides high semantic confidence and acts as a global
         gate that suppresses non-lesion background textures.
       - Mid layer (weight ~0.30): Captures localized lesion groups (exudates, cotton wool spots).
       - Early layer (weight ~0.20): Restores sharp boundaries and fine-grained localization
         for tiny microaneurysms and dot hemorrhages.
       Equation:
         CAM_fused = (w_early * CAM_early + w_mid * CAM_mid + w_deep * CAM_deep) / sum(w)

    3. Min-Max Re-normalization:
       Ensures the fused activation distribution spans [0, 1] cleanly for downstream thresholding.

    Args:
        cam_maps: List of 2D numpy arrays [CAM_early, CAM_mid, CAM_deep].
        target_size: Desired output dimensions as (height, width).
        layer_weights: Importance weights for each layer (defaults to [0.2, 0.3, 0.5]).

    Returns:
        2D numpy array float heatmap in range [0, 1] of shape target_size.
    """
    if not cam_maps:
        raise ValueError("cam_maps list cannot be empty.")

    h, w = target_size
    num_maps = len(cam_maps)

    if layer_weights is None:
        if num_maps == 3:
            layer_weights = [0.2, 0.3, 0.5]
        elif num_maps == 2:
            layer_weights = [0.35, 0.65]
        else:
            layer_weights = [1.0 / num_maps] * num_maps

    if len(layer_weights) != num_maps:
        raise ValueError(f"Length of layer_weights ({len(layer_weights)}) must match cam_maps ({num_maps})")

    # Normalize weights so they sum to 1.0
    norm_weights = np.array(layer_weights, dtype=np.float32)
    norm_weights /= np.sum(norm_weights)

    fused_map = np.zeros((h, w), dtype=np.float32)

    for cam, weight in zip(cam_maps, norm_weights):
        # Resize CAM map to full resolution (w, h for OpenCV)
        cam_resized = cv2.resize(cam.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        fused_map += weight * cam_resized

    # Final normalization to [0, 1]
    f_min, f_max = np.min(fused_map), np.max(fused_map)
    if f_max - f_min > 1e-8:
        fused_map = (fused_map - f_min) / (f_max - f_min)
    else:
        fused_map = np.zeros_like(fused_map)

    return fused_map


def generate_fused_cam(
    model: nn.Module,
    input_tensor: torch.Tensor,
    target_class: Optional[int] = None,
    target_size: Optional[Tuple[int, int]] = None,
    layer_weights: Optional[List[float]] = None,
) -> np.ndarray:
    """Complete pipeline: Extract multi-scale Grad-CAM++ maps and fuse them.

    Args:
        model: MultiTaskEfficientNet or MultiTaskHeadWrapper instance.
        input_tensor: (1, 3, H, W) normalized input tensor.
        target_class: Target class index.
        target_size: Desired (height, width) tuple. Defaults to (H, W) of input_tensor.
        layer_weights: Optional custom weights per scale.

    Returns:
        2D numpy array fused CAM in range [0, 1].
    """
    if target_size is None:
        target_size = (input_tensor.shape[2], input_tensor.shape[3])

    named_layers = get_multiscale_target_layers(model)
    cam_maps: List[np.ndarray] = []

    for name, layer in named_layers:
        cam = grad_cam_plusplus(
            model=model,
            target_layer=layer,
            input_tensor=input_tensor,
            target_class=target_class,
        )
        cam_maps.append(cam)

    fused_cam = fuse_multiscale_cams(
        cam_maps=cam_maps,
        target_size=target_size,
        layer_weights=layer_weights,
    )
    return fused_cam


def extract_lesion_candidates(
    fused_cam: np.ndarray,
    min_area: int = 15,
    max_area_ratio: float = 0.35,
    min_threshold: float = 0.25,
    apply_circular_mask: bool = True,
) -> Dict[str, Any]:
    """Segment and extract discrete lesion candidates from a continuous fused CAM.

    Process:
    1. Per-image adaptive thresholding via Otsu's method on the continuous activation map.
    2. Enforce a minimum threshold floor (min_threshold) to eliminate background noise in low-activation images.
    3. Morphological opening/closing to isolate discrete lesion blobs.
    4. 8-connectivity Connected Component Analysis (CCA) to quantify:
       - Bounding box (x_min, y_min, width, height)
       - Centroid coordinate (cx, cy)
       - Lesion pixel area
       - Peak & mean activation intensity within each blob.

    Args:
        fused_cam: 2D float heatmap in range [0, 1] of shape (H, W).
        min_area: Minimum pixel area to filter out single-pixel noise artifacts.
        max_area_ratio: Maximum fraction of total image area (filters diffuse background).
        min_threshold: Minimum activation cutoff floor in [0, 1].
        apply_circular_mask: Whether to mask out rectangular image corners outside the retinal aperture.

    Returns:
        Dictionary containing:
        - 'num_lesions': Total count of localized lesion candidates.
        - 'lesion_candidates': List of candidate metadata dicts.
        - 'binary_mask': 2D uint8 binary mask (0 or 255).
        - 'threshold_value': Computed adaptive threshold (in range [0, 1]).
    """
    h, w = fused_cam.shape[:2]
    total_pixels = h * w

    # Step 1: Scale to uint8 [0, 255] and apply subtle smoothing
    cam_uint8 = np.uint8(255 * np.clip(fused_cam, 0.0, 1.0))

    if apply_circular_mask:
        retina_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.circle(retina_mask, (w // 2, h // 2), int(min(h, w) * 0.48), 255, -1)
        cam_uint8 = cv2.bitwise_and(cam_uint8, cam_uint8, mask=retina_mask)

    blurred = cv2.GaussianBlur(cam_uint8, (3, 3), 0.8)

    # Step 2: Adaptive Otsu Binarization
    otsu_val, raw_mask = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    
    # Floor Otsu threshold at min_threshold to avoid over-segmenting normal/low-activation fundus
    effective_thresh = max(otsu_val, int(min_threshold * 255))
    _, binary_mask = cv2.threshold(blurred, effective_thresh, 255, cv2.THRESH_BINARY)

    # Step 3: Morphological filtering (remove isolated noise, fill small holes)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_OPEN, kernel)
    binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_CLOSE, kernel)

    # Step 4: Connected Component Analysis
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(binary_mask, connectivity=8)

    lesion_candidates: List[Dict[str, Any]] = []
    max_area_pixels = total_pixels * max_area_ratio

    for label_id in range(1, num_labels):  # Skip label 0 (background)
        x = int(stats[label_id, cv2.CC_STAT_LEFT])
        y = int(stats[label_id, cv2.CC_STAT_TOP])
        box_w = int(stats[label_id, cv2.CC_STAT_WIDTH])
        box_h = int(stats[label_id, cv2.CC_STAT_HEIGHT])
        area = int(stats[label_id, cv2.CC_STAT_AREA])
        cx, cy = centroids[label_id]

        # Area filtering: discard tiny single-pixel spikes and giant diffuse masks
        if area < min_area or area > max_area_pixels:
            continue

        # Extract activation metrics inside this specific lesion blob
        blob_mask = (labels == label_id)
        blob_activations = fused_cam[blob_mask]
        max_act = float(np.max(blob_activations)) if blob_activations.size > 0 else 0.0
        mean_act = float(np.mean(blob_activations)) if blob_activations.size > 0 else 0.0

        lesion_candidates.append({
            "lesion_id": len(lesion_candidates) + 1,
            "bounding_box": (x, y, box_w, box_h),
            "centroid": (round(float(cx), 2), round(float(cy), 2)),
            "area": area,
            "max_activation": round(max_act, 4),
            "mean_activation": round(mean_act, 4),
        })

    return {
        "num_lesions": len(lesion_candidates),
        "lesion_candidates": lesion_candidates,
        "binary_mask": binary_mask,
        "threshold_value": round(float(effective_thresh / 255.0), 4),
    }


def overlay_lesion_detections(
    rgb_image: np.ndarray,
    lesion_candidates: List[Dict[str, Any]],
    fused_cam: Optional[np.ndarray] = None,
    alpha: float = 0.35,
    box_color: Tuple[int, int, int] = (0, 255, 128),  # Vibrant neon green
    centroid_color: Tuple[int, int, int] = (255, 50, 50),  # Red
) -> np.ndarray:
    """Render localized lesion candidate bounding boxes and centroids onto the fundus image.

    Args:
        rgb_image: Original uint8 RGB image of shape (H, W, 3).
        lesion_candidates: List of detected candidate dicts from extract_lesion_candidates.
        fused_cam: Optional 2D float CAM [0, 1] to blend underneath boxes.
        alpha: CAM overlay blending factor.
        box_color: Bounding box RGB tuple.
        centroid_color: Centroid marker RGB tuple.

    Returns:
        Overlaid uint8 RGB image.
    """
    canvas = rgb_image.copy()
    h, w = canvas.shape[:2]

    # If fused CAM provided, blend JET colormap underneath
    if fused_cam is not None:
        cam_resized = cv2.resize(fused_cam.astype(np.float32), (w, h))
        cam_uint8 = np.uint8(255 * np.clip(cam_resized, 0.0, 1.0))
        heatmap_bgr = cv2.applyColorMap(cam_uint8, cv2.COLORMAP_JET)
        heatmap_rgb = cv2.cvtColor(heatmap_bgr, cv2.COLOR_BGR2RGB)
        canvas = np.uint8((1.0 - alpha) * canvas.astype(np.float32) + alpha * heatmap_rgb.astype(np.float32))

    # Draw each detected lesion candidate
    for lesion in lesion_candidates:
        x, y, bw, bh = lesion["bounding_box"]
        cx, cy = int(lesion["centroid"][0]), int(lesion["centroid"][1])
        lid = lesion["lesion_id"]

        # Bounding box
        cv2.rectangle(canvas, (x, y), (x + bw, y + bh), box_color, 2)

        # Centroid dot
        cv2.circle(canvas, (cx, cy), 3, centroid_color, -1)

        # Label tag
        label = f"#{lid}"
        cv2.putText(
            canvas,
            label,
            (x, max(14, y - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            canvas,
            label,
            (x, max(14, y - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            box_color,
            1,
            cv2.LINE_AA,
        )

    return canvas

