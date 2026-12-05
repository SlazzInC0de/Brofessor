# playground

Early experiments, kept for reference.

Day 1-3 started here with a single-file proof of concept (traced figure, labels, notes, narration, doubt chat). It became
the real app in `frontend/` and was removed: its figure was traced from a copyrighted illustration.

| Folder | What it is |
|---|---|
| `trace/` | `segment.py` + `strokes.py`: turn an anatomy-style figure into organ outlines and inner strokes (the idea behind Phase 5 figure tracing) |
| `figure/` | `make_figure.py`: the original schematic digestive-system figure used by the sample lesson, drawn from hand-written control points |
| `tts/` | narration audio scripts (Edge / Sarvam) |

Voice: the player plays `audio/<lang>/<step>.mp3` when present. Generate them with Sarvam:
```bash
cd playground/tts
$env:SARVAM_API_KEY = "your-key"        # PowerShell
python generate_sarvam.py --lang hinglish
python generate_sarvam.py --lang english
python generate_sarvam.py --compare     # every Hinglish persona for step s1, to pick a voice
```
Free option without an API key (Microsoft Edge neural voices, unofficial, good for prototyping):
```bash
pip install edge-tts
python generate_edge.py --lang hinglish     # or --voice hi-IN-MadhurNeural for a male voice
python generate_edge.py --compare
```
Without audio files it falls back to the best browser voice it can find (open the demo in Microsoft Edge for its natural voices) (robotic; on Windows a Hindi voice can be added under Settings > Time & language > Speech).

Known limits: segmentation seeds and label positions are hand-picked. Automating them is the Phase 5 research item (D-010).

## Running the tracer on your own figure
```bash
pip install opencv-python scikit-image numpy
cd playground/trace
python segment.py your_figure.png   # edit SEEDS in the file first
python strokes.py your_figure.png
```
