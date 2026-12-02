"""
Figure image + named part boxes -> drawable strokes (Phase 5, D-021). Generalises playground/trace (D-010)
so no seeds are picked by hand: a vision model names the parts and gives a box for each; this module
segments and traces them.

  1. Clean: remove label text and leader lines (small / thin dark ink) by inpainting.
     Line art (black lines on white) keeps its lines: only text-sized blobs are removed.
  2. Foreground mask -> body silhouette (outer outline of the whole figure).
  3. Each part: GrabCut seeded with its box, limited to the foreground -> part mask -> outline contours.
     Fallback when GrabCut gives nothing sensible: foreground inside the box.
  4. Detail strokes: edges inside each part, skeletonised to single lines (drawn only when a step asks, D-008).

Output matches frontend/src/board/templates/figure.ts: {bbox, body, organs: {part: {outline, detail, centroid}}}
in pixels of the working image (longest side WORK px).
"""
from __future__ import annotations
import cv2
import numpy as np

WORK = 900
NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _load(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None: raise ValueError("unreadable image")
    s = WORK / max(img.shape[:2])
    if s < 1: img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    elif s > 1.6: img = cv2.resize(img, None, fx=min(s, 2.5), fy=min(s, 2.5), interpolation=cv2.INTER_CUBIC)
    return img


def _is_colour(img: np.ndarray) -> bool:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    ink = hsv[..., 2] < 235
    if ink.sum() < 50: return False
    return ((hsv[..., 1] > 40) & ink).sum() / ink.sum() > 0.35


def _text_like(dark: np.ndarray) -> np.ndarray:
    """Connected components of dark ink that look like letters (small, not long thin lines)."""
    H, W = dark.shape
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark.astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    lim = max(10, int(0.045 * max(H, W)))
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if h <= lim and w <= lim * 1.6 and a < lim * lim * 0.6: keep[i] = True
    return keep[lab]


def clean(img: np.ndarray) -> tuple[np.ndarray, bool]:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    colour = _is_colour(img)
    dark = (V < 90) & (S < 110)
    if colour:
        # colour figure: all thin dark ink is labels, leader lines and borders -> remove it
        thick = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0
        kill = dark & ~thick
    else:
        kill = _text_like(dark)
    kill = cv2.dilate(kill.astype(np.uint8), np.ones((3, 3), np.uint8))
    return (cv2.inpaint(img, kill, 3, cv2.INPAINT_TELEA) if kill.any() else img.copy()), colour


def foreground(img: np.ndarray, colour: bool) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    bg = np.median(np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]), axis=0)
    diff = np.abs(img.astype(int) - bg).sum(axis=2)
    m = ((diff > 40) | (colour & (S > 25) & (V > 40))).astype(np.uint8) if colour else (diff > 60).astype(np.uint8)
    k = max(3, WORK // 150)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k * 2 + 1, k * 2 + 1), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # fill holes: line drawings become solid shapes
    ff = m.copy(); h, w = m.shape
    pad = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(ff, pad, (0, 0), 1)
    holes = (ff == 0)
    m[holes] = 1
    return m


def _poly(c: np.ndarray, eps: float) -> list[list[int]]:
    p = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).astype(int).tolist()
    return p + [p[0]] if len(p) > 2 else []


def outlines(mask: np.ndarray, min_area: float, eps: float = 1.6, external: bool = True) -> list[list[list[int]]]:
    cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL if external else cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    out = [_poly(c, eps) for c in sorted(cs, key=cv2.contourArea, reverse=True) if cv2.contourArea(c) >= min_area]
    return [o for o in out if o][:6]


def _trace_skeleton(sk: np.ndarray) -> list[list[tuple[int, int]]]:
    sk = sk.astype(bool).copy(); h, w = sk.shape

    def neigh(y, x):
        return [(y + dy, x + dx) for dy, dx in NB if 0 <= y + dy < h and 0 <= x + dx < w and sk[y + dy, x + dx]]

    pts = list(zip(*np.nonzero(sk)))
    deg = {p: len(neigh(*p)) for p in pts}
    order = [p for p in pts if deg[p] == 1] + [p for p in pts if deg[p] > 2] + pts
    lines = []
    for s in order:
        if not sk[s]: continue
        cur, run = s, [s]; sk[s] = False
        while (n := neigh(*cur)):
            cur = n[0]; sk[cur] = False; run.append(cur)
        if len(run) > 1: lines.append(run)
    return lines


def details(gray: np.ndarray, mask: np.ndarray, limit: int = 12) -> list[list[list[int]]]:
    from skimage.morphology import skeletonize
    inner = cv2.erode(mask.astype(np.uint8), np.ones((7, 7), np.uint8))
    if inner.sum() < 50: return []
    e = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 30, 80)
    e = cv2.dilate(((e > 0) & (inner > 0)).astype(np.uint8), np.ones((2, 2), np.uint8))
    runs = sorted(_trace_skeleton(skeletonize(e > 0)), key=len, reverse=True)[:limit]
    out = []
    for r in runs:
        if len(r) < 14: continue
        a = np.array([[x, y] for y, x in r], np.float32).reshape(-1, 1, 2)
        p = cv2.approxPolyDP(a, 1.4, False).reshape(-1, 2).astype(int).tolist()
        if len(p) >= 2: out.append(p)
    return out


def _part_mask(img: np.ndarray, fg: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    H, W = fg.shape
    x0, y0, x1, y1 = box
    rect_mask = np.zeros_like(fg); rect_mask[y0:y1, x0:x1] = 1
    inside_fg = fg & rect_mask
    area = (x1 - x0) * (y1 - y0)
    m = None
    if x1 - x0 > 8 and y1 - y0 > 8 and (x1 - x0) < W - 2 and (y1 - y0) < H - 2:
        gc = np.where(rect_mask > 0, cv2.GC_PR_BGD, cv2.GC_BGD).astype(np.uint8)
        gc[(inside_fg > 0)] = cv2.GC_PR_FGD
        # the centre of the box is very likely the part
        cx, cy, rx, ry = (x0 + x1) // 2, (y0 + y1) // 2, max(2, (x1 - x0) // 8), max(2, (y1 - y0) // 8)
        core = np.zeros_like(fg); core[cy - ry:cy + ry, cx - rx:cx + rx] = 1
        gc[(core > 0) & (fg > 0)] = cv2.GC_FGD
        try:
            bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
            cv2.grabCut(img, gc, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
            m = (((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)) & (fg > 0) & (rect_mask > 0)).astype(np.uint8)
        except cv2.error:
            m = None
    if m is None or m.sum() < 0.08 * area or m.sum() > 0.97 * max(1, inside_fg.sum()) and inside_fg.sum() > 0.9 * area:
        m = inside_fg
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # keep the component(s) nearest the box centre
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    if n > 2:
        big = [i for i in range(1, n) if st[i, 4] >= 0.15 * st[1:, 4].max()]
        m = np.isin(lab, big).astype(np.uint8)
    return m


def trace(path: str, parts: list[dict]) -> dict:
    """parts: [{"key": "left_ventricle", "box": [x0, y0, x1, y1]}] with boxes in 0..1000 of width/height."""
    img = _load(path)
    H, W = img.shape[:2]
    cleaned, colour = clean(img)
    fg = foreground(cleaned, colour)
    if fg.sum() < 0.01 * H * W:
        raise ValueError("figure has no clear foreground")
    gray = cv2.cvtColor(cleaned, cv2.COLOR_BGR2GRAY)
    body = outlines(fg, min_area=0.02 * fg.sum(), eps=2.0)
    if not body: raise ValueError("no outline found")
    organs = {}
    for p in parts:
        bx = [max(0, min(1000, float(v))) for v in p["box"]]
        x0, x1 = sorted((int(bx[0] / 1000 * W), int(bx[2] / 1000 * W)))
        y0, y1 = sorted((int(bx[1] / 1000 * H), int(bx[3] / 1000 * H)))
        padx, pady = max(2, (x1 - x0) // 25), max(2, (y1 - y0) // 25)
        x0, y0, x1, y1 = max(0, x0 - padx), max(0, y0 - pady), min(W, x1 + padx), min(H, y1 + pady)
        if x1 - x0 < 6 or y1 - y0 < 6: continue
        m = _part_mask(cleaned, fg, (x0, y0, x1, y1))
        if m.sum() < 20: continue
        out = outlines(m, min_area=max(12, 0.04 * m.sum()), eps=1.5)
        if not out: continue
        ys, xs = np.nonzero(m)
        organs[p["key"]] = {"outline": out, "detail": details(gray, m), "centroid": [int(xs.mean()), int(ys.mean())]}
    xs = [x for c in body for x, _ in c]; ys = [y for c in body for _, y in c]
    bbox = [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]
    return {"bbox": bbox, "body": body, "organs": organs, "size": [W, H]}


def looks_boxy(data: dict) -> bool:
    """Most parts are plain rectangles -> it is a block diagram; tracing it gives wobbly boxes, templates do it better."""
    boxy = 0
    for o in data["organs"].values():
        c = np.array(o["outline"][0], np.float32)
        if len(c) < 4: continue
        area = cv2.contourArea(c); x, y, w, h = cv2.boundingRect(c)
        approx = cv2.approxPolyDP(c.reshape(-1, 1, 2), 0.04 * cv2.arcLength(c.reshape(-1, 1, 2), True), True)
        if w * h and area / (w * h) > 0.85 and len(approx) <= 6: boxy += 1
    return boxy >= max(2, 0.6 * len(data["organs"]))
