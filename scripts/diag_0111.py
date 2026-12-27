import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
import torch
from src.dataset import get_transforms
from src.lesion_localization import (
    extract_lesion_candidates,
    extract_retina_tissue_mask,
    generate_fused_cam,
)
from src.model import MultiTaskHeadWrapper, build_model
from src.utils import preprocess_fundus_image

device = "cpu"
model = build_model("efficientnet_b3", pretrained=False, checkpoint_path="outputs/checkpoints/best_model.pth", device=device)
model.eval()
tf = get_transforms("val", img_size=224)
dr_wrapper = MultiTaskHeadWrapper(model, target_task="dr")

for name in ["IDRiD_0111.jpg", "IDRiD_0060.jpg", "IDRiD_0230.jpg", "IDRiD_0128.jpg", "IDRiD_0078.jpg"]:
    bgr = cv2.imread(f"data/raw/IDRiD/Test/images/{name}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    proc = preprocess_fundus_image(rgb, target_size=(224, 224), method="ben_graham")
    x = tf(proc).unsqueeze(0).to(device)
    with torch.no_grad():
        out = model(x)
        probs = torch.softmax(out["dr_logits"], dim=1).numpy()[0]
        pred_dr = int(np.argmax(probs))
    mask = extract_retina_tissue_mask(rgb, margin_erode_pct=0.035)
    cam = generate_fused_cam(dr_wrapper, x, target_class=pred_dr, target_size=(h, w), layer_weights=[0.20, 0.30, 0.50])
    cam_m = cam.copy()
    cam_m[mask == 0] = 0.0
    res = extract_lesion_candidates(
        cam_m, rgb_image=rgb, min_area=20, max_area_ratio=0.15,
        min_threshold=0.25, tissue_mask=mask, apply_circular_mask=True,
    )

    cam_u8 = np.uint8(255 * np.clip(cam_m, 0, 1))
    cam_u8 = cv2.bitwise_and(cam_u8, cam_u8, mask=mask)
    blurred = cv2.GaussianBlur(cam_u8, (3, 3), 0.8)
    otsu, _ = cv2.threshold(blurred[mask > 0], 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    eff = max(otsu, int(0.25 * 255))
    _, bmask = cv2.threshold(blurred, eff, 255, cv2.THRESH_BINARY)
    bmask = cv2.bitwise_and(bmask, bmask, mask=mask)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    bmask = cv2.morphologyEx(cv2.morphologyEx(bmask, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    n, _, stats, _ = cv2.connectedComponentsWithStats(bmask, connectivity=8)
    areas = sorted(
        [(int(stats[i, cv2.CC_STAT_AREA]), round(int(stats[i, cv2.CC_STAT_AREA]) / (h * w) * 100, 1)) for i in range(1, n)],
        reverse=True,
    )[:5]
    kept = res["num_lesions"]
    print(
        f"{name} ({w}x{h}) dr={pred_dr} ({probs[pred_dr]*100:.1f}%) | "
        f"tissue={np.mean(mask>0)*100:.1f}% | cam_max={cam_m.max():.3f} otsu={otsu/255:.3f} eff={eff/255:.3f} | "
        f"kept={kept} | raw_blobs={areas}"
    )
