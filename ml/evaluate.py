"""
Evaluate a run on the held-out lecture decks (files the model never saw), against the baselines.

    python ml/evaluate.py --run final [--run aclfig-only]

Reports, per run:
  - accuracy, macro-F1, per-class precision / recall / F1, confusion matrix
  - the gate Brofessor actually uses: drawable recall (diagrams + illustrations still sent to the vision model)
    and the share of vision calls saved, at the threshold picked on validation
  - the MAX_VISION budget per deck: drawable figures reached within the first 6 calls, page order vs ranked
  - CPU latency of the exported ONNX model, if present
Baselines on the same test figures: today's rule (send everything, in page order) and a logistic regression on
hand-crafted image features. Writes ml/results/<run>/eval.json, confusion.png, errors.html; ml/results/summary.json.
"""
from __future__ import annotations
import argparse, base64, html, json, time
from collections import defaultdict
from pathlib import Path
import numpy as np
from common import CLASSES, SEND, RESULTS, figclass, slide_items, acl_items, load_run, predict_paths, device

BUDGET = 6


def per_class(y, p) -> dict:
    from sklearn.metrics import precision_recall_fscore_support
    pr, rc, f1, n = precision_recall_fscore_support(y, p, labels=list(range(len(CLASSES))), average=None, zero_division=0)
    return {c: {"precision": float(pr[i]), "recall": float(rc[i]), "f1": float(f1[i]), "support": int(n[i])} for i, c in enumerate(CLASSES)}


def macro(y, p) -> float:
    from sklearn.metrics import f1_score
    present = sorted(set(y))                      # classes absent from the test set do not drag the mean to 0
    return float(f1_score(y, p, labels=present, average="macro", zero_division=0))


def gate(items, probs, threshold) -> dict:
    preds = [{"label": CLASSES[int(np.argmax(pr))], "p": dict(zip(CLASSES, map(float, pr)))} for pr in probs]
    drawable = [it["label"] in SEND for it in items]
    _, skipped = figclass.plan(list(range(len(items))), preds, budget=len(items), threshold=threshold)
    sk = set(skipped)
    kept_drawable = sum(1 for i, d in enumerate(drawable) if d and i not in sk)
    # budget view: per deck, in page order, how many drawable figures get one of the BUDGET vision calls
    decks = defaultdict(list)
    for i, it in enumerate(items): decks[it["source"]].append(i)
    before = after = total = calls_before = calls_after = 0
    for idx in decks.values():
        idx.sort(key=lambda i: (items[i]["page"], items[i]["order"]))
        total += sum(drawable[i] for i in idx)
        first = idx[:BUDGET]
        before += sum(drawable[i] for i in first); calls_before += len(first)
        chosen, _ = figclass.plan(idx, [preds[i] for i in idx], BUDGET, threshold)
        after += sum(drawable[i] for i in chosen); calls_after += len(chosen)
    return {"threshold": threshold, "figures": len(items), "drawable": int(sum(drawable)),
            "drawable_recall": kept_drawable / max(1, sum(drawable)), "vision_calls_saved": len(sk) / max(1, len(items)),
            "precision_of_sent": (kept_drawable / max(1, len(items) - len(sk))),
            "budget": {"per_deck": BUDGET, "decks": len(decks), "drawable_in_decks": total,
                       "reached_page_order": before, "reached_ranked": after,
                       "calls_page_order": calls_before, "calls_ranked": calls_after}}


def confusion_png(y, p, path: Path, title: str) -> None:
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import confusion_matrix
    cm = confusion_matrix(y, p, labels=list(range(len(CLASSES))))
    norm = cm / np.maximum(1, cm.sum(1, keepdims=True))
    fig, ax = plt.subplots(figsize=(6.2, 5.4), dpi=160)
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(CLASSES)), CLASSES, rotation=35, ha="right"); ax.set_yticks(range(len(CLASSES)), CLASSES)
    ax.set_xlabel("predicted"); ax.set_ylabel("true (hand label)")
    for i in range(len(CLASSES)):
        for j in range(len(CLASSES)):
            if cm[i, j]: ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if norm[i, j] > 0.55 else "#1c2530", fontsize=9)
    ax.set_title(title, fontsize=11, loc="left"); fig.tight_layout(); fig.savefig(path); plt.close(fig)


def errors_html(items, y, p, probs, path: Path) -> None:
    import cv2
    rows = []
    for it, t, q, pr in zip(items, y, p, probs):
        if t == q: continue
        img = cv2.imread(it["path"]); s = 220 / max(img.shape[:2])
        img = cv2.resize(img, None, fx=min(1, s), fy=min(1, s))
        b64 = base64.b64encode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])[1]).decode()
        rows.append(f"<figure><img src='data:image/jpeg;base64,{b64}'><figcaption><b>{CLASSES[t]}</b> &rarr; {CLASSES[q]} "
                    f"({max(pr):.0%})<br><small>{html.escape(it['source'])} p.{it['page']}</small></figcaption></figure>")
    path.write_text("<!doctype html><meta charset=utf-8><title>Errors</title><style>body{font:13px system-ui;display:flex;"
                    "flex-wrap:wrap;gap:12px;padding:12px}figure{margin:0;width:230px}img{max-width:220px;border:1px solid #ccd}"
                    f"</style><h2 style='width:100%'>{len(rows)} misclassified test figures</h2>" + "".join(rows), encoding="utf-8")


def baselines(test, y) -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from features import features
    out = {}
    drawable = sum(it["label"] in SEND for it in test)
    out["send_everything"] = {"drawable_recall": 1.0, "vision_calls_saved": 0.0, "precision_of_sent": drawable / max(1, len(test))}
    train = acl_items() + [s for s in slide_items() if s["split"] == "train"]
    if len({t["label"] for t in train}) >= 2:
        Xtr = np.stack([features(t["path"]) for t in train]); ytr = [CLASSES.index(t["label"]) for t in train]
        Xte = np.stack([features(t["path"]) for t in test])
        lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced")).fit(Xtr, ytr)
        p = lr.predict(Xte)
        out["logreg_features"] = {"accuracy": float(np.mean(np.array(p) == np.array(y))), "macro_f1": macro(y, p),
                                  "per_class": per_class(y, p)}
    return out


def onnx_latency(n: int = 50) -> dict | None:
    model = figclass.MODEL_DIR / "figclass.onnx"
    if not model.is_file(): return None
    import onnxruntime as ort
    s = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    x = np.random.rand(1, 3, figclass.SIZE, figclass.SIZE).astype(np.float32)
    for _ in range(5): s.run(None, {s.get_inputs()[0].name: x})
    t0 = time.perf_counter()
    for _ in range(n): s.run(None, {s.get_inputs()[0].name: x})
    return {"ms_per_figure_cpu": (time.perf_counter() - t0) / n * 1000, "model_mb": model.stat().st_size / 1e6}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="append", required=True, help="repeatable: compare several runs")
    ap.add_argument("--no-baselines", action="store_true")
    a = ap.parse_args()
    test = [s for s in slide_items() if s["split"] == "test"]
    if len(test) < 20: raise SystemExit(f"Only {len(test)} labelled test figures: label more in label.py (aim for 250+)")
    y = [CLASSES.index(t["label"]) for t in test]
    summary = {"test_figures": len(test), "test_decks": len({t["source"] for t in test}),
               "test_classes": {c: y.count(i) for i, c in enumerate(CLASSES)}, "runs": {}}
    for name in a.run:
        model, meta = load_run(name)
        probs = np.array(predict_paths(model, [t["path"] for t in test], device()))
        p = probs.argmax(1).tolist()
        out = RESULTS / name; out.mkdir(parents=True, exist_ok=True)
        res = {"run": name, "accuracy": float(np.mean(np.array(p) == np.array(y))), "macro_f1": macro(y, p),
               "per_class": per_class(y, p), "gate": gate(test, probs, meta["threshold"]), "meta": meta}
        (out / "eval.json").write_text(json.dumps(res, indent=2))
        confusion_png(y, p, out / "confusion.png", f"{name}: {len(test)} figures from {summary['test_decks']} unseen decks")
        errors_html(test, y, p, probs, out / "errors.html")
        summary["runs"][name] = {k: res[k] for k in ("accuracy", "macro_f1", "gate")}
        g = res["gate"]
        print(f"\n== {name} ==\naccuracy {res['accuracy']:.3f}  macro-F1 {res['macro_f1']:.3f}")
        print(f"gate @ {g['threshold']}: drawable recall {g['drawable_recall']:.3f}, vision calls saved {g['vision_calls_saved']:.1%}")
        b = g["budget"]
        print(f"budget {BUDGET}/deck: drawable figures reached {b['reached_page_order']} (page order) -> {b['reached_ranked']} (ranked)")
    if not a.no_baselines:
        summary["baselines"] = baselines(test, y)
        lr = summary["baselines"].get("logreg_features")
        if lr: print(f"\nbaseline logistic regression on image features: macro-F1 {lr['macro_f1']:.3f}")
    lat = onnx_latency()
    if lat: summary["onnx"] = lat; print(f"ONNX on CPU: {lat['ms_per_figure_cpu']:.1f} ms per figure, {lat['model_mb']:.1f} MB")
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\n-> {RESULTS}")


if __name__ == "__main__":
    main()
