"""Phase 8: the figure-type classifier that decides which figures get a vision call (D-024)."""
import json
from pathlib import Path
import cv2
import numpy as np
import pytest
from app.material import figclass
from app.material.extract import Figure, Material

FIX = Path(__file__).parent / "fixtures"


def pred(label, p, rest=None):
    probs = {c: 0.0 for c in figclass.CLASSES}
    probs[label] = p
    for c, v in (rest or {}).items(): probs[c] = v
    return {"label": label, "p": probs}


def test_letterbox_keeps_aspect_and_pads_white():
    img = np.zeros((100, 400, 3), np.uint8)                       # wide black strip
    out = figclass.letterbox(img, 224)
    assert out.shape == (224, 224, 3) and out.dtype == np.uint8
    assert (out[0] == 255).all() and (out[-1] == 255).all()       # padding above and below
    assert (out[112, 10] == 0).all()                              # content spans the full width
    rgba = np.zeros((50, 50, 4), np.uint8)                        # fully transparent -> white
    assert (figclass.letterbox(rgba, 64) == 255).all()


def test_to_input_is_normalised_chw():
    x = figclass.to_input(np.full((224, 224, 3), 255, np.uint8))
    assert x.shape == (3, 224, 224) and x.dtype == np.float32
    assert np.allclose(x[:, 0, 0], (1 - figclass.MEAN) / figclass.STD)


def test_plan_skips_confident_non_drawables_and_ranks_the_rest():
    figs = ["logo", "unsure_plot", "diagram", "photo", "illustration"]
    preds = [pred("decor", 0.97), pred("plot", 0.55, {"diagram": 0.4}), pred("diagram", 0.9),
             pred("photo", 0.85), pred("illustration", 0.6, {"diagram": 0.1})]
    chosen, skipped = figclass.plan(figs, preds, budget=6, threshold=0.8)
    assert skipped == ["logo", "photo"]
    assert chosen == ["diagram", "illustration", "unsure_plot"]   # by p(diagram)+p(illustration)
    chosen, _ = figclass.plan(figs, preds, budget=1, threshold=0.8)
    assert chosen == ["diagram"]


def test_get_is_none_when_off_or_missing(monkeypatch, tmp_path):
    assert figclass.get() is None                                 # conftest switches it off
    monkeypatch.setenv("BROFESSOR_FIGCLASS", "on")
    monkeypatch.setenv("BROFESSOR_FIGCLASS_MODEL", str(tmp_path / "nope.onnx"))
    assert figclass.get() is None


def test_onnx_classifier_end_to_end(monkeypatch, tmp_path):
    model = tmp_path / "figclass.onnx"
    model.write_bytes((FIX / "tiny_figclass.onnx").read_bytes())
    (tmp_path / "figclass.json").write_text(json.dumps({"classes": figclass.CLASSES, "threshold": 0.7, "version": "t1"}))
    monkeypatch.setenv("BROFESSOR_FIGCLASS", "on")
    monkeypatch.setenv("BROFESSOR_FIGCLASS_MODEL", str(model))
    clf = figclass.get()
    assert clf is not None and clf.threshold == 0.7 and clf.version == "t1"
    red = tmp_path / "red.png"; cv2.imwrite(str(red), np.full((300, 200, 3), (0, 0, 255), np.uint8))
    out = clf.predict([str(red), str(FIX / "cell.png"), str(tmp_path / "missing.png")])
    assert out[0]["label"] == "photo"                             # the stand-in model maps red -> photo
    assert abs(sum(out[1]["p"].values()) - 1) < 1e-5
    assert out[2]["label"] == "decor"                             # unreadable file never crashes analysis


def test_analysis_skips_vision_for_confident_non_drawables(monkeypatch, tmp_path):
    from app.material import analyze as an

    class Fake:
        threshold, version = 0.8, "fake"

        def __init__(self, label): self.label = label

        def predict(self, paths): return [pred(self.label, 0.95) for _ in paths]

    m = Material("abcdef123456", "deck.pdf", "pdf", [], [Figure("fig1", 1, 400, 300, "fig1.png")])
    monkeypatch.setattr(an, "mdir", lambda mid: tmp_path)

    monkeypatch.setattr(figclass, "get", lambda: Fake("photo"))
    notes: list[str] = []
    chosen, types = an.choose_figures(m, notes)
    assert chosen == [] and types["fig1"]["type"] == "photo" and "no vision call" in notes[0]

    monkeypatch.setattr(figclass, "get", lambda: Fake("diagram"))
    chosen, types = an.choose_figures(m, [])
    assert [f.id for f in chosen] == ["fig1"]

    monkeypatch.setattr(figclass, "get", lambda: None)            # no model: page order, as before
    chosen, types = an.choose_figures(m, [])
    assert [f.id for f in chosen] == ["fig1"] and types == {}
