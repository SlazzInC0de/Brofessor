"""
Collect candidate figures from a folder of lecture PDFs / PPTX files, exactly as Brofessor's extractor finds them.

    python ml/collect.py --src "E:\\SEM 5"

Uses backend/app/material/extract.py (same size rules, same vector-diagram rendering), without its per-upload caps.
Near-duplicates (the same slide image in a deck and in a merged PDF of the whole course) are kept once, by dHash.
Writes ml/data/slides/images/<id>.png and ml/data/slides/manifest.csv. Re-running adds only new files.
"""
from __future__ import annotations
import argparse, shutil, tempfile, time
from pathlib import Path
import cv2
from common import SLIDES, read_csv, write_csv
from app.material import extract

FIELDS = ["id", "source", "page", "w", "h", "origin", "dhash"]


def dhash(path: Path) -> int:
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    small = cv2.resize(img, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def near(h: int, seen: list[int], dist: int = 3) -> bool:
    return any(bin(h ^ s).count("1") <= dist for s in seen)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="folder with PDFs / PPTX (searched recursively)")
    ap.add_argument("--per-doc", type=int, default=60, help="at most this many figures per file")
    ap.add_argument("--max-mb", type=int, default=300, help="skip files larger than this")
    ap.add_argument("--stop-after", type=int, default=0, help="seconds; start no new file after this (resume later)")
    a = ap.parse_args()

    extract.MAX_FIGURES, extract.MAX_PAGES = a.per_doc, 5000
    (SLIDES / "images").mkdir(parents=True, exist_ok=True)
    rows = read_csv(SLIDES / "manifest.csv")
    scanned_path = SLIDES / "scanned.txt"                  # every file already read, figures or not
    done = {r["source"] for r in rows} | set(scanned_path.read_text(encoding="utf-8").splitlines() if scanned_path.is_file() else [])
    seen = [int(r["dhash"]) for r in rows]
    src = Path(a.src)
    files = sorted([p for p in src.rglob("*") if p.suffix.lower() in {".pdf", ".pptx"}], key=lambda p: p.stat().st_size)
    t0, added, dupes = time.time(), 0, 0
    for k, f in enumerate(files, 1):
        rel = str(f.relative_to(src)).replace("\\", "/")
        if rel in done: continue
        if a.stop_after and time.time() - t0 > a.stop_after:
            print("stopping early: run again to continue"); break
        if f.stat().st_size > a.max_mb * 1024 * 1024:
            print(f"[{k}/{len(files)}] skip (too big) {rel}"); continue
        m = extract.Material("0" * 12, f.name, extract.KINDS[f.suffix.lower()])
        with tempfile.TemporaryDirectory() as tmp:
            try:
                data = f.read_bytes()
                (extract._pdf if m.kind == "pdf" else extract._pptx)(data, m, Path(tmp))
            except Exception as e:
                print(f"[{k}/{len(files)}] could not read {rel}: {e}"); continue
            n = 0
            for fig in m.figures:
                p = Path(tmp) / fig.file
                h = dhash(p)
                if near(h, seen): dupes += 1; continue
                seen.append(h)
                fid = f"s{len(rows) + 1:05d}"
                shutil.copy(p, SLIDES / "images" / f"{fid}.png")
                rows.append({"id": fid, "source": rel, "page": fig.page, "w": fig.w, "h": fig.h, "origin": fig.source, "dhash": h})
                n += 1
        added += n
        print(f"[{k}/{len(files)}] {n:3d} figures  {rel}")
        write_csv(SLIDES / "manifest.csv", rows, FIELDS)       # save as we go: safe to stop and resume
        with scanned_path.open("a", encoding="utf-8") as fh: fh.write(rel + "\n")
    print(f"\n{added} new figures ({dupes} near-duplicates dropped), {len(rows)} in total, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
