"""Shared paths, labels, splits and model code for the figure classifier (run every script from the repo root)."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.material import figclass  # noqa: E402  (letterbox, to_input, CLASSES: one source of truth with serving)

CLASSES = figclass.CLASSES
SEND = figclass.SEND
DATA = ROOT / "ml" / "data"
SLIDES = DATA / "slides"
ACL = DATA / "aclfig"
RUNS = ROOT / "ml" / "runs"            # weights, ignored by git
RESULTS = ROOT / "ml" / "results"      # metrics and charts, committed
TEST_SHARE = 4                          # 4 of every 10 source files are test-only


def read_csv(path: Path) -> list[dict]:
    if not path.is_file(): return []
    with path.open(newline="", encoding="utf-8") as f: return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    tmp.replace(path)


def split_of(source: str) -> str:
    """Split by source file, never by figure: figures from one deck look alike, so a deck is either all
    train or all test. Otherwise the test score would measure memorised decks, not new material."""
    h = int(hashlib.sha1(source.lower().encode()).hexdigest(), 16)
    return "test" if h % 10 < TEST_SHARE else "train"


def slide_items(labelled_only: bool = True) -> list[dict]:
    """Lecture-slide figures: id, path, source, page, order, split, label ('' if unlabelled)."""
    labels = {r["id"]: r["label"] for r in read_csv(SLIDES / "labels.csv")}
    out = []
    for i, r in enumerate(read_csv(SLIDES / "manifest.csv")):
        lab = labels.get(r["id"], "")
        if lab == "skip" or (labelled_only and lab not in CLASSES): continue
        out.append({"id": r["id"], "path": str(SLIDES / "images" / f"{r['id']}.png"), "source": r["source"],
                    "page": int(r["page"]), "order": i, "split": split_of(r["source"]), "label": lab, "domain": "slides"})
    return out


def acl_items() -> list[dict]:
    return [{"id": r["id"], "path": str(ACL / "images" / f"{r['id']}.png"), "source": "aclfig", "page": 0, "order": 0,
             "split": "train", "label": r["label"], "domain": "aclfig"} for r in read_csv(ACL / "manifest.csv")]


def build_model(pretrained: bool = True):
    import torch.nn as nn
    from torchvision.models import mobilenet_v3_large, MobileNet_V3_Large_Weights
    m = mobilenet_v3_large(weights=MobileNet_V3_Large_Weights.DEFAULT if pretrained else None)
    m.classifier[-1] = nn.Linear(m.classifier[-1].in_features, len(CLASSES))
    return m


def load_run(name: str):
    import torch
    d = RUNS / name
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    m = build_model(pretrained=False)
    m.load_state_dict(torch.load(d / "model.pt", map_location="cpu", weights_only=True))
    return m.eval(), meta


def predict_paths(model, paths: list[str], device: str = "cpu", batch: int = 64) -> "list[list[float]]":
    """Class probabilities per image, with exactly the preprocessing the backend uses."""
    import cv2, numpy as np, torch
    model = model.to(device).eval()
    out: list[list[float]] = []
    with torch.no_grad():
        for i in range(0, len(paths), batch):
            xs = []
            for p in paths[i:i + batch]:
                img = cv2.imread(p, cv2.IMREAD_UNCHANGED)
                if img is None: img = np.full((32, 32, 3), 255, np.uint8)
                xs.append(figclass.to_input(figclass.letterbox(img)))
            logits = model(torch.from_numpy(np.stack(xs)).to(device))
            out.extend(torch.softmax(logits.float(), 1).cpu().tolist())
    return out


def device() -> str:
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"
