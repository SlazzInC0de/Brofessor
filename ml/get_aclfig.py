"""
Download ACL-Fig (1,671 hand-labelled scientific figures, 19 types; CC BY-NC 4.0) and map it to Brofessor's classes.

    python ml/get_aclfig.py

Source: https://huggingface.co/datasets/citeseerx/ACL-fig. Its types are mapped onto the classes the vision prompt
already uses (diagram / illustration / plot / photo / text / decor); types that fit none are dropped.
Writes ml/data/aclfig/images/<id>.png and ml/data/aclfig/manifest.csv.
"""
from __future__ import annotations
from collections import Counter
import cv2
import numpy as np
from common import ACL, write_csv

# checked in this order: "line graph" must become plot before "graph" can become diagram
RULES = [
    ("decor", ["word cloud", "wordcloud", "word_cloud", "logo"]),
    ("plot", ["line", "bar", "box", "pie", "scatter", "pareto", "histogram", "plot", "chart", "curve", "heat"]),
    ("diagram", ["table", "confusion", "tree", "venn", "architecture", "neural", "graph", "diagram", "flow", "network"]),
    ("illustration", ["map", "sketch", "drawing"]),
    ("text", ["algorithm", "text", "grammar", "code", "equation", "screenshot", "listing"]),
    ("photo", ["natural", "photo", "image", "picture"]),
]


def map_label(name: str) -> str | None:
    n = name.lower().replace("-", " ").replace("_", " ")
    for cls, keys in RULES:
        if any(k.replace("_", " ") in n for k in keys): return cls
    return None


def main() -> None:
    from datasets import load_dataset, Image as HFImage, ClassLabel
    ds = load_dataset("citeseerx/ACL-fig")
    (ACL / "images").mkdir(parents=True, exist_ok=True)
    rows, orig, dropped = [], Counter(), Counter()
    for split in ds:
        d = ds[split]
        img_col = next(c for c, f in d.features.items() if isinstance(f, HFImage))
        lab_col = (next((c for c, f in d.features.items() if isinstance(f, ClassLabel)), None)
                   or next((c for c in d.column_names if c != img_col and any(k in c.lower() for k in ("label", "class", "category", "type"))), None))
        if lab_col is None: raise SystemExit(f"No label column in {d.features}; tell Claude what this prints")
        names = d.features[lab_col].names if isinstance(d.features[lab_col], ClassLabel) else None
        print(f"{split}: {len(d)} rows, image='{img_col}', label='{lab_col}'")
        for ex in d:
            raw = ex[lab_col]
            name = names[raw] if names is not None else str(raw)
            cls = map_label(name)
            orig[name] += 1
            if cls is None: dropped[name] += 1; continue
            img = ex[img_col].convert("RGB")
            if min(img.size) < 32: dropped[name] += 1; continue
            fid = f"a{len(rows) + 1:05d}"
            cv2.imwrite(str(ACL / "images" / f"{fid}.png"), cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR))
            rows.append({"id": fid, "label": cls, "orig_label": name})
    write_csv(ACL / "manifest.csv", rows, ["id", "label", "orig_label"])
    print("\nmapping:")
    for name, n in sorted(orig.items()):
        print(f"  {name:32s} {n:5d} -> {map_label(name) or 'dropped'}")
    print(f"\n{len(rows)} figures kept: {dict(Counter(r['label'] for r in rows))}")


if __name__ == "__main__":
    main()
