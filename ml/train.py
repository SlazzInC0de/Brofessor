"""
Fine-tune MobileNetV3-Large (ImageNet weights) to classify figures.

    python ml/train.py --name aclfig-only --no-slides     # 1st pass: public data only, used to pre-label slides
    python ml/train.py --name final                       # ACL-Fig + your labelled lecture figures (train decks)

Test decks (common.split_of) are never used here. 15% of the training pool is held out for validation: it picks the
best epoch and the skip threshold (the lowest confidence at which a "not drawable" prediction may skip the vision
model while still keeping >= 97% of drawable figures on validation).
Writes ml/runs/<name>/model.pt, meta.json and history.json.
"""
from __future__ import annotations
import argparse, json, random, time
from collections import Counter
import numpy as np
from common import CLASSES, SEND, RUNS, acl_items, slide_items, build_model, device, figclass


class FigDataset:
    """Module level (not inside main) so DataLoader workers can pickle it on Windows."""

    def __init__(self, items: list[dict], train: bool):
        import torch
        from torchvision.transforms import v2 as T
        self.items, self.train = items, train
        self.aug = T.Compose([T.RandomAffine(degrees=3, translate=(0.03, 0.03), scale=(0.9, 1.05), fill=255),
                              T.ColorJitter(0.25, 0.25, 0.25, 0.02), T.RandomGrayscale(0.1)])
        self.mean = torch.tensor(figclass.MEAN).view(3, 1, 1)
        self.std = torch.tensor(figclass.STD).view(3, 1, 1)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i):
        import cv2, torch
        it = self.items[i]
        img = cv2.imread(it["path"], cv2.IMREAD_UNCHANGED)
        if img is None: img = np.full((32, 32, 3), 255, np.uint8)
        x = torch.from_numpy(figclass.letterbox(img)).permute(2, 0, 1)      # uint8 3xHxW, same pixels as serving
        if self.train: x = self.aug(x)
        return (x.float() / 255 - self.mean) / self.std, CLASSES.index(it["label"])


def macro_f1(y, p) -> float:
    from sklearn.metrics import f1_score
    return float(f1_score(y, p, labels=list(range(len(CLASSES))), average="macro", zero_division=0))


def pick_threshold(y: list[int], probs: np.ndarray, target: float = 0.97) -> tuple[float, dict]:
    """Lowest threshold whose drawable recall stays >= target (lower threshold = more figures skipped)."""
    send_idx = [CLASSES.index(c) for c in SEND]
    drawable = np.isin(np.array(y), send_idx)
    best = (0.99, {})
    for t in np.round(np.arange(0.5, 0.991, 0.01), 2):
        top = probs.argmax(1); conf = probs.max(1)
        skip = (~np.isin(top, send_idx)) & (conf >= t)
        recall = float((drawable & ~skip).sum() / max(1, drawable.sum()))
        if recall >= target:
            best = (float(t), {"val_drawable_recall": recall, "val_skipped": float(skip.mean())}); break
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--no-slides", action="store_true", help="train on ACL-Fig only")
    ap.add_argument("--no-acl", action="store_true", help="train on lecture figures only")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--slide-weight", type=float, default=3.0, help="sampling weight of a lecture figure vs a paper figure")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--scratch", action="store_true", help="random init instead of ImageNet weights (smoke tests only)")
    a = ap.parse_args()

    import torch, torch.nn as nn
    from torch.utils.data import DataLoader, WeightedRandomSampler

    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    pool = ([] if a.no_acl else acl_items()) + ([] if a.no_slides else [s for s in slide_items() if s["split"] == "train"])
    if not pool: raise SystemExit("No training data: run get_aclfig.py and/or collect.py + label.py first")
    rng = random.Random(a.seed)
    by_cls: dict[str, list[dict]] = {}
    for it in pool: by_cls.setdefault(it["label"], []).append(it)
    train, val = [], []
    for cls, its in by_cls.items():                         # stratified 85 / 15
        rng.shuffle(its); k = max(1, round(len(its) * 0.15)) if len(its) > 3 else 0
        val += its[:k]; train += its[k:]
    print(f"train {len(train)}  val {len(val)}  classes {dict(Counter(i['label'] for i in train))}")

    counts = Counter(i["label"] for i in train)
    weights = [(1.0 / counts[i["label"]]) * (a.slide_weight if i["domain"] == "slides" else 1.0) for i in train]
    sampler = WeightedRandomSampler(weights, num_samples=len(train), replacement=True)
    dl = DataLoader(FigDataset(train, True), batch_size=a.batch, sampler=sampler, num_workers=a.workers, persistent_workers=a.workers > 0)
    vl = DataLoader(FigDataset(val, False), batch_size=a.batch, num_workers=a.workers)

    dev = device(); print("device:", dev, torch.cuda.get_device_name(0) if dev == "cuda" else "")
    model = build_model(pretrained=not a.scratch).to(dev)
    if a.scratch:                       # torchvision's MobileNetV3 BN momentum (0.01) is tuned for long ImageNet runs
        for mod in model.modules():
            if isinstance(mod, nn.BatchNorm2d): mod.momentum = 0.1
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=a.epochs * len(dl), pct_start=0.15)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)
    scaler = torch.amp.GradScaler(enabled=dev == "cuda")
    out = RUNS / a.name; out.mkdir(parents=True, exist_ok=True)
    best, hist = -1.0, []
    for ep in range(1, a.epochs + 1):
        model.train(); t0, tot, n = time.time(), 0.0, 0
        for x, y in dl:
            x, y = x.to(dev, non_blocking=True), y.to(dev, non_blocking=True)
            with torch.autocast(dev, enabled=dev == "cuda"):
                loss = loss_fn(model(x), y)
            opt.zero_grad(set_to_none=True); scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += loss.item() * len(y); n += len(y)
        model.eval(); ys, ps = [], []
        with torch.no_grad():
            for x, y in vl:
                ps.append(torch.softmax(model(x.to(dev)).float(), 1).cpu().numpy()); ys += y.tolist()
        probs = np.concatenate(ps) if ps else np.zeros((0, len(CLASSES)))
        f1 = macro_f1(ys, probs.argmax(1)) if len(ys) else 0.0
        hist.append({"epoch": ep, "loss": tot / max(1, n), "val_macro_f1": f1, "seconds": time.time() - t0})
        print(f"epoch {ep:2d}  loss {tot / max(1, n):.3f}  val macro-F1 {f1:.3f}  {time.time() - t0:.0f}s")
        if f1 > best:
            best = f1; torch.save(model.state_dict(), out / "model.pt")
            thr, info = pick_threshold(ys, probs) if len(ys) else (0.9, {})
            meta = {"name": a.name, "classes": CLASSES, "size": figclass.SIZE, "best_epoch": ep, "val_macro_f1": f1,
                    "threshold": thr, **info, "train_size": len(train), "val_size": len(val),
                    "train_classes": dict(counts), "data": {"aclfig": not a.no_acl, "slides": not a.no_slides}, "args": vars(a)}
            (out / "meta.json").write_text(json.dumps(meta, indent=2))
    (out / "history.json").write_text(json.dumps(hist, indent=2))
    print(f"\nbest val macro-F1 {best:.3f}  ->  {out}")


if __name__ == "__main__":
    main()
