import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import cv2
import numpy as np
import pandas as pd
import torch

from src.dataset import get_transforms
from src.model import build_model
from src.utils import preprocess_fundus_image

device = "cuda" if torch.cuda.is_available() else "cpu"
model = build_model("efficientnet_b3", pretrained=False, checkpoint_path="outputs/checkpoints/best_model.pth", device=device)
model.eval()
tf = get_transforms("val", img_size=224)

csv_path = pathlib.Path("data/raw/Groundtruths/b. IDRiD_Disease Grading_Testing Labels.csv")
df = pd.read_csv(csv_path)
df.columns = [c.strip() for c in df.columns]
img_dir = pathlib.Path("data/raw/IDRiD/Test/images")
print("CSV sample names:", df["Image name"].head(3).tolist())
print("Dir sample files:", sorted(p.name for p in img_dir.glob("*.jpg"))[:3])

rows = []
with torch.no_grad():
    for _, r in df.iterrows():
        name = str(r["Image name"]).strip()
        fname = name if name.lower().endswith(".jpg") else f"{name}.jpg"
        p = img_dir / fname
        if not p.exists():
            continue
        dr_gt = int(r["Retinopathy grade"])
        dme_raw = int(r["Risk of macular edema"])
        dme_gt = 1 if dme_raw > 0 else 0
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        proc = preprocess_fundus_image(rgb, target_size=(224, 224), method="ben_graham")
        x = tf(proc).unsqueeze(0).to(device)
        out = model(x)
        dr_probs = torch.softmax(out["dr_logits"], dim=1).cpu().numpy()[0]
        dme_prob = float(torch.sigmoid(out["dme_logits"]).cpu().item())
        pred_dr = int(np.argmax(dr_probs))
        rows.append((
            fname, bgr.shape[1], bgr.shape[0],
            dr_gt, dme_raw, dme_gt, pred_dr,
            round(float(dr_probs[0]) * 100, 2),
            round(float(dr_probs[4]) * 100, 2),
            round(float(dr_probs[pred_dr]) * 100, 2),
            round(dme_prob * 100, 2),
        ))

res = pd.DataFrame(rows, columns=[
    "file", "w", "h", "dr_gt", "dme_raw", "dme_gt", "pred_dr",
    "p_dr0%", "p_dr4%", "p_pred%", "p_dme%"
])
print(f"\nEvaluated {len(res)} test images on {device.upper()}")

print("\n=== 1. BEST: NO DR (GT=0) + NO DME (GT=0) [highest P(DR=0) & lowest P(DME)] ===")
c1 = res[(res.dr_gt == 0) & (res.dme_gt == 0) & (res.pred_dr == 0)].copy()
c1["score"] = (c1["p_dr0%"] / 100.0) * (1.0 - c1["p_dme%"] / 100.0)
print(c1.sort_values("score", ascending=False).head(5).drop(columns=["score"]).to_string(index=False))

print("\n=== 2. BEST: DR PRESENT + NO DME (GT DR>=2, DME=0) [lowest P(DME)] ===")
c2 = res[(res.dr_gt >= 2) & (res.dme_gt == 0)].sort_values("p_dme%", ascending=True)
print(c2.head(5).to_string(index=False))

print("\n=== 3. BEST: DME POSITIVE (GT DME=2, DR=0..2 clean contrast) [highest P(DME)] ===")
c3 = res[res.dme_raw == 2].sort_values("p_dme%", ascending=False)
print(c3.head(5).to_string(index=False))

print("\n=== 4. BEST: EXTREME IN BOTH (GT DR=4 & DME>=1) [highest P(DR=4) * P(DME)] ===")
c4 = res[(res.dr_gt == 4) & (res.dme_raw >= 1)].copy()
c4["score"] = (c4["p_dr4%"] / 100.0) * (c4["p_dme%"] / 100.0)
print(c4.sort_values("score", ascending=False).head(8).drop(columns=["score"]).to_string(index=False))
