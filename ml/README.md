# Figure classifier

A MobileNetV3 that labels every figure found in uploaded material **before** any vision-model call, so Brofessor
spends its vision budget only on figures it can actually redraw. Design and results: [D-030](../docs/decisions.md).

| Class | Examples | What Brofessor does |
|---|---|---|
| `diagram` | boxes and arrows, trees, graphs, tables, flowcharts, arrays | vision model, rebuilt with board templates |
| `illustration` | anatomy, cells, apparatus, maps | vision model, traced stroke by stroke |
| `plot` | line, bar, scatter, pie charts | skipped |
| `photo` | photographs, app screenshots | skipped |
| `text` | screenshots of code, equations, pages of text | skipped |
| `decor` | logos, icons, banners, clip art | skipped |

These are the vision prompt's own `diagram / illustration / skip` decisions, split so that errors are readable.
A figure is skipped only when the model is confident (threshold picked on validation so that at least 97% of
drawable figures still reach the vision model); the rest are ranked by p(diagram) + p(illustration).

## Data
- **Lecture figures (ground truth):** every candidate figure `backend/app/material/extract.py` finds in a semester of
  lecture PDFs and PPTX files, near-duplicates removed by dHash, labelled by hand in `label.py`.
  Split **by file**: 4 in 10 files are test-only, so the test score is on decks the model never saw.
- **ACL-Fig** ([citeseerx/ACL-fig](https://huggingface.co/datasets/citeseerx/ACL-fig), 1,671 labelled figures from
  papers, CC BY-NC 4.0), mapped onto the six classes, adds variety to training.

## Run (from the repo root, with a GPU if you have one)
```bash
python -m venv ml/.venv && ml/.venv/Scripts/activate          # Windows; source ml/.venv/bin/activate elsewhere
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
pip install -r ml/requirements.txt

python ml/collect.py --src "path/to/lecture/folder"           # candidate figures, as the app sees them
python ml/get_aclfig.py                                         # public data
python ml/train.py --name aclfig-only --no-slides               # first model, from public data only
python ml/prelabel.py --run aclfig-only                         # its guesses become label suggestions
python ml/label.py                                              # http://localhost:8765, one key per figure
python ml/train.py --name final                                 # public + labelled lecture figures
python ml/export.py --run final                                 # -> backend/app/material/models/figclass.onnx
python ml/evaluate.py --run final --run aclfig-only             # unseen decks, vs baselines -> ml/results/
```
`ml/data/` and `ml/runs/` stay local; `ml/results/` and the exported model are committed.

## Files
| File | Does |
|---|---|
| `collect.py` | runs the app's own extractor over a folder, without upload caps; dedups; resumable |
| `get_aclfig.py` | downloads ACL-Fig and maps its 19 types onto the six classes |
| `label.py` | a one-page labelling tool (stdlib only), keys 1-6, Enter accepts the suggestion |
| `train.py` | fine-tunes MobileNetV3-Large; class-balanced sampling; picks the epoch and the skip threshold on validation |
| `prelabel.py` | label suggestions from a trained run |
| `evaluate.py` | macro-F1, per-class scores, confusion matrix, the skip gate, the vision budget per deck, error gallery, baselines |
| `features.py` | hand-crafted image features for the logistic-regression baseline |
| `export.py` | ONNX export with a PyTorch-vs-ONNX parity check on real figures |
| `common.py` | paths, the by-file split, model and preprocessing (imported from the backend, so train and serve match) |
