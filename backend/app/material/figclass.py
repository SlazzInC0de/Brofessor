"""
Figure-type classifier (Phase 8, D-024): a small CNN that labels every candidate figure before any vision-LLM call.

Why: extract.py keeps any image big enough to be a figure, and each one used to cost a vision call (capped at
MAX_VISION, taken in page order). Logos, photos, plots and screenshots of text burnt that budget while real
diagrams later in the deck were never looked at. The classifier mirrors the vision prompt's own decision:

  diagram       boxes, arrows, trees, graphs, tables, flowcharts   -> vision model (rebuilt with templates)
  illustration  organic drawings: anatomy, apparatus, maps         -> vision model (traced)
  plot | photo | text | decor                                      -> skipped, no vision call

A figure is skipped only when the classifier is confident; the rest are ranked by how likely they are to be
drawable, so the vision budget goes to the best candidates first. Trained in ml/ (MobileNetV3, exported to ONNX);
everything here is numpy + OpenCV + onnxruntime, CPU only. If the model or onnxruntime is missing, or
BROFESSOR_FIGCLASS=off, get() returns None and analysis behaves exactly as before.
"""
from __future__ import annotations
import json, os
from pathlib import Path
from typing import Optional
import numpy as np

MODEL_DIR = Path(__file__).parent / "models"
SIZE = 224
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
CLASSES = ["diagram", "illustration", "plot", "photo", "text", "decor"]
SEND = {"diagram", "illustration"}
DEFAULT_THRESHOLD = 0.8


def letterbox(img_bgr: np.ndarray, size: int = SIZE) -> np.ndarray:
    """Any figure -> size x size RGB uint8: longest side scaled to `size`, centred on white.
    Figures are long and thin as often as square, so they are padded, never stretched or cropped.
    Shared with training (ml/data.py imports it), so train and serve see identical pixels."""
    import cv2
    if img_bgr.ndim == 2: img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_GRAY2BGR)
    elif img_bgr.shape[2] == 4:
        a = img_bgr[..., 3:4].astype(np.float32) / 255
        img_bgr = (img_bgr[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    h, w = img_bgr.shape[:2]
    s = size / max(h, w)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    small = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    out = np.full((size, size, 3), 255, np.uint8)
    y, x = (size - nh) // 2, (size - nw) // 2
    out[y:y + nh, x:x + nw] = small
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB)


def to_input(rgb: np.ndarray) -> np.ndarray:
    """uint8 HxWx3 RGB -> float32 3xHxW, ImageNet-normalised."""
    return ((rgb.astype(np.float32) / 255 - MEAN) / STD).transpose(2, 0, 1)


def softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


class FigClassifier:
    def __init__(self, model_path: Path):
        import onnxruntime as ort
        meta_path = model_path.with_suffix(".json")
        self.meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        self.classes: list[str] = self.meta.get("classes", CLASSES)
        self.size: int = int(self.meta.get("size", SIZE))
        self.threshold: float = float(self.meta.get("threshold", DEFAULT_THRESHOLD))
        self.version: str = str(self.meta.get("version", model_path.stat().st_size))
        opts = ort.SessionOptions(); opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_path), opts, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name

    def predict(self, paths: list[str], batch: int = 16) -> list[dict]:
        """One dict per path: {"label", "p": {class: prob}}. Unreadable images come back as decor with p=1."""
        import cv2
        out: list[dict] = []
        for i in range(0, len(paths), batch):
            chunk = paths[i:i + batch]
            arrs, ok = [], []
            for p in chunk:
                img = cv2.imread(p, cv2.IMREAD_UNCHANGED)
                ok.append(img is not None)
                if img is not None: arrs.append(to_input(letterbox(img, self.size)))
            probs = softmax(self.session.run(None, {self.input: np.stack(arrs)})[0]) if arrs else np.zeros((0, len(self.classes)))
            k = 0
            for good in ok:
                if not good:
                    out.append({"label": "decor", "p": {c: float(c == "decor") for c in self.classes}}); continue
                row = probs[k]; k += 1
                out.append({"label": self.classes[int(row.argmax())], "p": {c: float(v) for c, v in zip(self.classes, row)}})
        return out


_cache: dict[str, Optional[FigClassifier]] = {}


def get() -> Optional[FigClassifier]:
    """The shared classifier, or None when it is switched off or unavailable (never raises)."""
    if os.environ.get("BROFESSOR_FIGCLASS", "on").lower() in {"off", "0", "false", "no"}: return None
    path = Path(os.environ.get("BROFESSOR_FIGCLASS_MODEL", MODEL_DIR / "figclass.onnx"))
    key = str(path)
    if key not in _cache:
        try: _cache[key] = FigClassifier(path) if path.is_file() else None
        except Exception: _cache[key] = None            # onnxruntime missing or a broken model: degrade, don't fail
    return _cache[key]


def p_send(pred: dict) -> float:
    return sum(v for c, v in pred["p"].items() if c in SEND)


def plan(figs: list, preds: list[dict], budget: int, threshold: float = DEFAULT_THRESHOLD) -> tuple[list, list]:
    """Which figures get a vision call. Confident non-drawables are skipped; everything else is ranked by
    p(diagram) + p(illustration), ties kept in page order, and the top `budget` are sent."""
    keep, skipped = [], []
    for i, (f, pr) in enumerate(zip(figs, preds)):
        if pr["label"] not in SEND and pr["p"].get(pr["label"], 0) >= threshold: skipped.append(f)
        else: keep.append((-p_send(pr), i, f))
    keep.sort(key=lambda t: (t[0], t[1]))
    return [f for _, _, f in keep[:budget]], skipped
