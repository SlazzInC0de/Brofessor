"""
Suggest a label for every lecture figure with a trained run, so labelling is mostly pressing Enter.

    python ml/prelabel.py --run aclfig-only

Writes ml/data/slides/preds.csv (id, label, p). label.py highlights the suggestion; you still decide every label.
"""
from __future__ import annotations
import argparse
from common import CLASSES, SLIDES, slide_items, load_run, predict_paths, device, write_csv


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); a = ap.parse_args()
    items = slide_items(labelled_only=False)
    model, _ = load_run(a.run)
    probs = predict_paths(model, [i["path"] for i in items], device())
    rows = [{"id": it["id"], "label": CLASSES[max(range(len(p)), key=p.__getitem__)], "p": f"{max(p):.3f}"} for it, p in zip(items, probs)]
    write_csv(SLIDES / "preds.csv", rows, ["id", "label", "p"])
    print(f"suggestions for {len(rows)} figures -> {SLIDES / 'preds.csv'}")


if __name__ == "__main__":
    main()
