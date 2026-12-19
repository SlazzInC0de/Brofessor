"""Hand-crafted image features for the non-deep baseline (logistic regression)."""
from __future__ import annotations
import cv2
import numpy as np

NAMES = ["aspect", "log_area", "white", "dark", "saturation", "colourful", "edges", "lines", "hv_lines",
         "entropy", "components", "colours"]


def features(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None: return np.zeros(len(NAMES), np.float32)
    h, w = img.shape[:2]
    s = 512 / max(h, w)
    if s < 1: img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    edges = cv2.Canny(gray, 80, 160)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 60, minLineLength=max(20, min(gray.shape) // 10), maxLineGap=4)
    n_lines, hv = 0, 0
    if lines is not None:
        n_lines = len(lines)
        for x1, y1, x2, y2 in lines.reshape(-1, 4):
            if abs(x1 - x2) <= 2 or abs(y1 - y2) <= 2: hv += 1
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64); hist /= hist.sum()
    entropy = -(hist[hist > 0] * np.log2(hist[hist > 0])).sum()
    dark = (gray < 100).astype(np.uint8)
    n_comp = cv2.connectedComponents(dark)[0]
    q = (img // 32).reshape(-1, 3)
    colours = len(np.unique(q[:: max(1, len(q) // 20000)], axis=0))
    px = gray.size
    return np.array([
        w / h, np.log(w * h), (gray > 235).mean(), (gray < 60).mean(), hsv[..., 1].mean() / 255,
        ((hsv[..., 1] > 60) & (hsv[..., 2] > 60)).mean(), edges.mean() / 255, n_lines / 100, hv / max(1, n_lines),
        entropy / 8, n_comp / (px / 1000), colours / 512,
    ], np.float32)
