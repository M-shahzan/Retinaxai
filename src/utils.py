"""RetinaXAI Utility Functions.

Contains retinal image preprocessing (Ben Graham, CLAHE, circle cropping),
evaluation metrics (Quadratic Weighted Kappa, ROC-AUC, Sensitivity, Specificity),
and the Clinical Decision Support Rule Engine.
"""

from __future__ import annotations

import os
import random
from typing import Any, Dict, Tuple

import cv2
import numpy as np
import torch
from sklearn.metrics import (
    accuracy_score,
    cohen_kappa_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

# Clinical Grade Definitions
DR_CLASSES = {
    0: "No DR",
    1: "Mild NPDR",
    2: "Moderate NPDR",
    3: "Severe NPDR",
    4: "Proliferative DR (PDR)",
}

DME_CLASSES = {
    0: "No DME",
    1: "DME Present",
}


def seed_everything(seed: int = 42) -> None:
    """Set random seed for reproducibility across Python, NumPy, and PyTorch."""
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def crop_retina_circle(img: np.ndarray, tol: int = 7) -> np.ndarray:
    """Crop black background margins around the circular retinal fundus region.

    Args:
        img: RGB image as uint8 numpy array.
        tol: Grayscale tolerance threshold for background detection.

    Returns:
        Cropped RGB image tightly framing the retinal circle.
    """
    if img.ndim == 2:
        mask = img > tol
        return img[np.ix_(mask.any(1), mask.any(0))]

    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    mask = gray > tol

    check_shape = img[:, :, 0][np.ix_(mask.any(1), mask.any(0))].shape[0]
    if check_shape == 0:
        return img  # Return original if overly dark

    img1 = img[:, :, 0][np.ix_(mask.any(1), mask.any(0))]
    img2 = img[:, :, 1][np.ix_(mask.any(1), mask.any(0))]
    img3 = img[:, :, 2][np.ix_(mask.any(1), mask.any(0))]
    return np.stack([img1, img2, img3], axis=-1)


def ben_graham_preprocessing(img: np.ndarray, sigma_x: int | None = None) -> np.ndarray:
    """Apply Ben Graham color normalization for retinal fundus images.

    Subtracts local average color (via Gaussian blur) to normalize variations
    in illumination, skin pigmentation, and camera exposures across patients.
    Automatically scales Gaussian blur sigma proportionally to the resolution
    so that uploaded web images (512-1024px) produce identical relative enhancement
    to high-res camera scans (3000-4500px).

    Args:
        img: RGB image as uint8 numpy array.
        sigma_x: Optional fixed sigma. If None, dynamically scales with image size.

    Returns:
        Color-normalized RGB image.
    """
    img = crop_retina_circle(img)
    h, w = img.shape[:2]
    # Dynamically scale sigma proportionally to resolution (min dimension / 380)
    if sigma_x is None:
        effective_sigma = max(1.0, float(min(h, w)) / 380.0)
    else:
        effective_sigma = float(sigma_x)

    # Scale local color to 4 * img - 4 * blur + 128
    blurred = cv2.GaussianBlur(img, (0, 0), effective_sigma)
    enhanced = cv2.addWeighted(img, 4, blurred, -4, 128)

    # Create smooth circular mask matching retinal aperture
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.circle(mask, (w // 2, h // 2), int(min(h, w) * 0.49), 255, -1)
    enhanced = cv2.bitwise_and(enhanced, enhanced, mask=mask)
    return enhanced


def apply_clahe(img: np.ndarray, clip_limit: float = 2.0, tile_grid: Tuple[int, int] = (8, 8)) -> np.ndarray:
    """Apply Contrast Limited Adaptive Histogram Equalization on the LAB L-channel.

    Accentuates fine retinal microvascular features, microaneurysms, and hard exudates.

    Args:
        img: RGB image as uint8 numpy array.
        clip_limit: Threshold for contrast limiting.
        tile_grid: Size of grid for histogram equalization.

    Returns:
        Contrast-enhanced RGB image.
    """
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)
    l_channel, a_channel, b_channel = cv2.split(lab)

    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid)
    cl = clahe.apply(l_channel)

    limg = cv2.merge((cl, a_channel, b_channel))
    enhanced_rgb = cv2.cvtColor(limg, cv2.COLOR_LAB2RGB)
    return enhanced_rgb


def preprocess_fundus_image(
    image_input: Any,
    target_size: Tuple[int, int] = (224, 224),
    method: str = "ben_graham",
) -> np.ndarray:
    """Preprocess a fundus image (from filepath or numpy array) for model input.

    Args:
        image_input: Filepath string, or uint8 RGB numpy array.
        target_size: (height, width) tuple.
        method: One of ['ben_graham', 'clahe', 'resize_only'].

    Returns:
        Preprocessed RGB image of size `target_size` with values in [0, 255].
    """
    if isinstance(image_input, str):
        if not os.path.exists(image_input):
            raise FileNotFoundError(f"Image not found at {image_input}")
        bgr = cv2.imread(image_input)
        if bgr is None:
            raise ValueError(f"Failed to read image at {image_input}")
        img = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    elif isinstance(image_input, np.ndarray):
        img = image_input.copy()
    else:
        raise TypeError("image_input must be a filepath str or numpy ndarray")

    if method == "ben_graham":
        img = ben_graham_preprocessing(img)
    elif method == "clahe":
        img = crop_retina_circle(img)
        img = apply_clahe(img)
    elif method == "resize_only":
        img = crop_retina_circle(img)

    img = cv2.resize(img, (target_size[1], target_size[0]), interpolation=cv2.INTER_AREA)
    return img


def get_clinical_assessment(
    dr_grade: int,
    dr_confidence: float,
    dme_status: int,
    dme_confidence: float,
    referral_risk: float | None = None,
) -> Dict[str, Any]:
    """Generate clinical risk triaging, natural-language explanation, and recommendations.

    Clinical Triaging Rubric:
    - Low Risk: DR 0 (No DR) AND DME 0.
    - Medium Risk: DR 1 (Mild) or DR 2 (Moderate) without DME, or borderline referral risk.
    - High Risk: DR 3 (Severe), DR 4 (Proliferative), OR DME 1 (Present).

    Args:
        dr_grade: Predicted DR severity grade (0-4).
        dr_confidence: Softmax probability for the predicted DR class.
        dme_status: Predicted DME status (0 or 1).
        dme_confidence: Probability of predicted DME status.
        referral_risk: Optional cumulative disease probability (1 - P(Grade 0)).

    Returns:
        Structured clinical dictionary containing risk level, explanation, and action items.
    """
    dr_name = DR_CLASSES.get(dr_grade, f"Class {dr_grade}")
    dme_name = DME_CLASSES.get(dme_status, f"Status {dme_status}")

    # Determine risk level with Safety-First clinical policy
    if dr_grade in [3, 4] or dme_status == 1:
        risk_level = "High"
        urgency = "Urgent (< 2-4 weeks)"
        badge_color = "#E53E3E"  # Red
    elif (dr_grade in [1, 2]) or (referral_risk is not None and referral_risk >= 0.30 and dr_grade == 0):
        risk_level = "Medium"
        urgency = "Moderate (3-6 months)"
        badge_color = "#DD6B20"  # Amber/Orange
    else:
        risk_level = "Low"
        urgency = "Routine (12 months)"
        badge_color = "#38A169"  # Green

    # Clinical descriptions & recommendations
    clinical_explanations = {
        0: "No clinical signs of diabetic retinopathy were detected in this retinal field. "
           "Retinal vascular caliber, optic disc, and macula appear normal.",
        1: "Mild non-proliferative diabetic retinopathy features observed. Minor microaneurysms "
           "are visible, indicating initial vascular wall weakening without macular threat.",
        2: "Moderate non-proliferative diabetic retinopathy detected. Presence of microaneurysms, "
           "dot/blot intraretinal hemorrhages, and potential hard exudates observed.",
        3: "Severe non-proliferative diabetic retinopathy detected with critical retinal ischemia. "
           "Extensive intraretinal hemorrhages in multiple quadrants and microvascular abnormalities present.",
        4: "Proliferative diabetic retinopathy (PDR) identified. Neovascularization and active fibrovascular "
           "proliferation detected, carrying high immediate risk of vitreous hemorrhage and retinal detachment.",
    }

    dme_explanations = {
        0: "No evidence of diabetic macular edema. The central foveal avascular zone (FAZ) appears intact.",
        1: "Diabetic Macular Edema (DME) detected. Hard exudates and fluid accumulation in close proximity "
           "to the fovea, threatening central visual acuity.",
    }

    recommendations = []
    if risk_level == "High":
        recommendations.append("Immediate referral to a Vitreoretinal Specialist for detailed fluorescein angiography (FFA) or Optical Coherence Tomography (OCT).")
        if dme_status == 1:
            recommendations.append("Evaluate for intravitreal anti-VEGF injections (e.g., Aflibercept, Ranibizumab) or focal macular laser photocoagulation.")
        if dr_grade == 4:
            recommendations.append("Prompt assessment for Panretinal Photocoagulation (PRP) to prevent neovascular glaucoma and tractional retinal detachment.")
        recommendations.append("Intensive glycemic control (target HbA1c < 7.0%) and strict blood pressure management under endocrinologist guidance.")
    elif risk_level == "Medium":
        recommendations.append("Schedule follow-up dilated fundus examination with an ophthalmologist in 3 to 6 months.")
        recommendations.append("Optimize blood glucose, blood pressure, and serum lipid levels to slow diabetic microvascular progression.")
        recommendations.append("Instruct patient on daily Amsler grid self-monitoring for any sudden central visual distortion.")
    else:
        recommendations.append("Routine annual comprehensive diabetic eye examination in 12 months.")
        recommendations.append("Maintain optimal glycemic control, healthy diet, and lifestyle habits.")

    return {
        "dr_grade": dr_grade,
        "dr_label": dr_name,
        "dr_confidence": round(float(dr_confidence) * 100, 2),
        "dme_status": dme_status,
        "dme_label": dme_name,
        "dme_confidence": round(float(dme_confidence) * 100, 2),
        "risk_level": risk_level,
        "urgency": urgency,
        "badge_color": badge_color,
        "explanation": f"{clinical_explanations[dr_grade]} {dme_explanations[dme_status]}",
        "recommendations": recommendations,
    }


def compute_classification_metrics(
    y_true_dr: np.ndarray,
    y_pred_dr: np.ndarray,
    y_true_dme: np.ndarray,
    y_pred_dme: np.ndarray,
    y_prob_dme: np.ndarray | None = None,
) -> Dict[str, float]:
    """Compute performance metrics including Accuracy, Quadratic Weighted Kappa, and F1."""
    # DR Metrics
    dr_acc = accuracy_score(y_true_dr, y_pred_dr)
    try:
        dr_qwk = cohen_kappa_score(y_true_dr, y_pred_dr, weights="quadratic")
    except Exception:
        dr_qwk = 0.0

    # DME Metrics
    dme_acc = accuracy_score(y_true_dme, y_pred_dme)
    dme_f1 = f1_score(y_true_dme, y_pred_dme, zero_division=0)
    dme_precision = precision_score(y_true_dme, y_pred_dme, zero_division=0)
    dme_recall = recall_score(y_true_dme, y_pred_dme, zero_division=0)

    metrics = {
        "dr_accuracy": float(dr_acc),
        "dr_quadratic_weighted_kappa": float(dr_qwk),
        "dme_accuracy": float(dme_acc),
        "dme_f1": float(dme_f1),
        "dme_precision": float(dme_precision),
        "dme_recall": float(dme_recall),
    }

    if y_prob_dme is not None and len(np.unique(y_true_dme)) > 1:
        try:
            metrics["dme_auc"] = float(roc_auc_score(y_true_dme, y_prob_dme))
        except Exception:
            metrics["dme_auc"] = 0.0

    return metrics
