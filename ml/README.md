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
  lecture PDFs and PPTX files, near-duplicates removed by dHash: 2,131 figures from 99 files. 600 of them are
  labelled (300 test, 300 train): labels proposed with AI assistance, then reviewed by hand in `review.py`
  (21 corrected). `label.py` is the one-key-per-figure tool for labelling from scratch.
  Split **by file**: 4 in 10 files are test-only, so the test score is on decks the model never saw.
- **ACL-Fig** ([citeseerx/ACL-fig](https://huggingface.co/datasets/citeseerx/ACL-fig), 1,671 labelled figures from
  papers, CC BY-NC 4.0; 3,342 figures across its splits), mapped onto the six classes, adds variety to training.

## Results
300 figures from 53 lecture decks the model never saw (`ml/results/`).

| | Accuracy | Macro-F1 | Drawable recall at the gate | Vision calls, 6 per deck | Drawable reached (of 89) |
|---|---|---|---|---|---|
| Send everything in page order (today) | - | - | 100% | 279 | 82 |
| **final** (ACL-Fig + lecture figures, threshold 0.73) | **82.3%** | **0.56** | **96.6%** | **135** | **85** |
| aclfig-only (threshold 0.50) | 77.7% | 0.51 | 89.9% | 121 | 79 |
| Logistic regression, hand-crafted features | 43% | 0.34 | - | - | - |

| Class (final) | Precision | Recall | F1 | Test figures |
|---|---|---|---|---|
| text | 0.94 | 0.87 | 0.90 | 137 |
| plot | 0.79 | 0.93 | 0.86 | 45 |
| diagram | 0.77 | 0.89 | 0.82 | 87 |
| photo | 0.58 | 0.58 | 0.58 | 12 |
| decor | 0.33 | 0.12 | 0.17 | 17 |
| illustration | 0.00 | 0.00 | 0.00 | 2 |

What it buys: half the vision calls, and 3 more drawable figures redrawn, because the 6 calls go to the most
drawable candidates instead of the first six. Weak spots: decor (banners and word-art read as text) and
illustration (lecture decks have very few, so the test set has two). CPU inference: 2.5 ms per figure,
16.8 MB ONNX. Confusion matrix: `ml/results/final/confusion.png`.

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
python ml/review.py                                             # http://localhost:8766, check labels class by class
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
| `review.py` | every label in a grid, grouped by class, with a dropdown to fix it; logs each correction |
| `prelabel.py` | label suggestions from a trained run |
| `evaluate.py` | macro-F1, per-class scores, confusion matrix, the skip gate, the vision budget per deck, error gallery, baselines |
| `features.py` | hand-crafted image features for the logistic-regression baseline |
| `export.py` | ONNX export with a PyTorch-vs-ONNX parity check on real figures |
| `common.py` | paths, the by-file split, model and preprocessing (imported from the backend, so train and serve match) |
