"""
Export a run to ONNX for the backend and check that it gives the same answers as PyTorch.

    python ml/export.py --run final

Writes backend/app/material/models/figclass.onnx and figclass.json (classes, input size, skip threshold, version).
"""
from __future__ import annotations
import argparse, hashlib, json
import numpy as np
from common import CLASSES, figclass, slide_items, acl_items, load_run, predict_paths


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); a = ap.parse_args()
    import torch, onnxruntime as ort
    model, meta = load_run(a.run)
    out = figclass.MODEL_DIR; out.mkdir(parents=True, exist_ok=True)
    onnx_path = out / "figclass.onnx"
    x = torch.zeros(1, 3, figclass.SIZE, figclass.SIZE)
    torch.onnx.export(model, x, str(onnx_path), input_names=["input"], output_names=["logits"],
                      dynamic_axes={"input": {0: "n"}, "logits": {0: "n"}}, opset_version=17, dynamo=False)

    # parity: the backend's numpy/OpenCV path vs the PyTorch path, on real figures
    paths = [i["path"] for i in (slide_items() or acl_items())[:32]]
    ref = np.array(predict_paths(model, paths, "cpu"))
    s = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    import cv2
    xs = np.stack([figclass.to_input(figclass.letterbox(cv2.imread(p, cv2.IMREAD_UNCHANGED))) for p in paths])
    got = figclass.softmax(s.run(None, {"input": xs})[0])
    diff = float(np.abs(ref - got).max()); agree = float((ref.argmax(1) == got.argmax(1)).mean())
    if agree < 1.0 or diff > 1e-3: raise SystemExit(f"ONNX disagrees with PyTorch (max diff {diff:.2e}, agreement {agree:.0%})")

    version = hashlib.sha1(onnx_path.read_bytes()).hexdigest()[:10]
    (out / "figclass.json").write_text(json.dumps({
        "classes": CLASSES, "size": figclass.SIZE, "threshold": meta["threshold"], "version": version, "run": a.run,
        "arch": "mobilenet_v3_large", "val_macro_f1": round(meta["val_macro_f1"], 4)}, indent=2))
    print(f"{onnx_path} ({onnx_path.stat().st_size / 1e6:.1f} MB), threshold {meta['threshold']}, "
          f"max diff vs PyTorch {diff:.1e} on {len(paths)} figures")


if __name__ == "__main__":
    main()
