"""
Uploaded material -> pages of text + candidate figures (Phase 5, D-021).

Supported: PDF (PyMuPDF), PPTX (python-pptx), TXT / MD.
- Text is kept per page (PDF page / PPT slide, speaker notes included) so every lesson step can cite its source pages.
- Figures: embedded raster images big enough to be diagrams, plus, for PDF pages whose diagram is vector art
  (common in slides exported to PDF), a render of the drawing area. Logos, icons and tiny images are skipped.
Everything is written to data/materials/<id>/ and the id is a hash of the file bytes, so re-uploading is free.
"""
from __future__ import annotations
import hashlib, io, json, re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from app import config

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 150
MAX_FIGURES = 12
MIN_FIG_W, MIN_FIG_H = 220, 160          # px; smaller images are logos/icons
KINDS = {".pdf": "pdf", ".pptx": "pptx", ".txt": "text", ".md": "text"}


class MaterialError(ValueError):
    pass


@dataclass
class Figure:
    id: str; page: int; w: int; h: int; file: str
    source: str = "image"                 # image | vector


@dataclass
class Page:
    n: int; text: str; figures: list[str] = field(default_factory=list)


@dataclass
class Material:
    id: str; name: str; kind: str
    pages: list[Page] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Material":
        return Material(d["id"], d["name"], d["kind"], [Page(**p) for p in d["pages"]], [Figure(**f) for f in d["figures"]])

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


def root() -> Path:
    return config.DATA_DIR / "materials"


def mdir(mid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", mid): raise MaterialError("bad material id")
    return root() / mid


def load(mid: str) -> Material | None:
    try: p = mdir(mid) / "material.json"
    except MaterialError: return None
    return Material.from_dict(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None


def _clean(t: str) -> str:
    t = t.replace(" ", " ").replace("\x0c", "\n")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def _keep_image(w: int, h: int) -> bool:
    return w >= MIN_FIG_W and h >= MIN_FIG_H and max(w / h, h / w) < 6


def _save_png(raw: bytes, out: Path) -> tuple[int, int] | None:
    """Re-encode any image format as PNG (flattening transparency onto white). None if unreadable."""
    import cv2, numpy as np
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None: return None
    if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        a = img[..., 3:4].astype(np.float32) / 255
        img = (img[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    h, w = img.shape[:2]
    if not _keep_image(w, h): return None
    if img.std() < 6: return None                                   # flat colour: a background, not a figure
    cv2.imwrite(str(out), img)
    return w, h


def _pdf(data: bytes, m: Material, figdir: Path) -> None:
    import pymupdf
    try: doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception: raise MaterialError("This PDF could not be opened")
    if doc.needs_pass: raise MaterialError("This PDF is password protected")
    seen: set[int] = set()
    for i, page in enumerate(doc):
        if i >= MAX_PAGES: break
        pg = Page(i + 1, _clean(page.get_text("text")))
        if len(m.figures) < MAX_FIGURES:
            got = False
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen or len(m.figures) >= MAX_FIGURES: continue
                seen.add(xref)
                try: img = doc.extract_image(xref)
                except Exception: continue
                fid = f"fig{len(m.figures) + 1}"
                size = _save_png(img["image"], figdir / f"{fid}.png")
                if size:
                    m.figures.append(Figure(fid, pg.n, *size, f"{fid}.png")); pg.figures.append(fid); got = True
            if not got:
                # vector diagram: many drawing commands in one area -> render just that area
                try: drawings = page.get_drawings()
                except Exception: drawings = []
                rects = [d["rect"] for d in drawings if d.get("rect") and d["rect"].width * d["rect"].height < page.rect.width * page.rect.height * 0.9]
                if len(rects) >= 12:
                    box = pymupdf.Rect(rects[0])
                    for r in rects[1:]: box |= r
                    box &= page.rect
                    if box.width > page.rect.width * 0.25 and box.height > page.rect.height * 0.2:
                        fid = f"fig{len(m.figures) + 1}"
                        pix = page.get_pixmap(clip=box + (-6, -6, 6, 6), dpi=150)
                        if _keep_image(pix.width, pix.height):
                            pix.save(str(figdir / f"{fid}.png"))
                            m.figures.append(Figure(fid, pg.n, pix.width, pix.height, f"{fid}.png", "vector")); pg.figures.append(fid)
        m.pages.append(pg)


def _pptx(data: bytes, m: Material, figdir: Path) -> None:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    try: prs = Presentation(io.BytesIO(data))
    except Exception: raise MaterialError("This PPTX could not be opened")

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(sh.shapes)
            else:
                yield sh

    seen: set[str] = set()
    for i, slide in enumerate(prs.slides):
        if i >= MAX_PAGES: break
        lines: list[str] = []
        pg = Page(i + 1, "")
        for sh in walk(slide.shapes):
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    t = "".join(r.text for r in para.runs).strip()
                    if t: lines.append(("  " * para.level) + t)
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE and len(m.figures) < MAX_FIGURES:
                try: blob = sh.image.blob
                except Exception: continue
                h = hashlib.sha1(blob).hexdigest()
                if h in seen: continue
                seen.add(h)
                fid = f"fig{len(m.figures) + 1}"
                size = _save_png(blob, figdir / f"{fid}.png")
                if size:
                    m.figures.append(Figure(fid, pg.n, *size, f"{fid}.png")); pg.figures.append(fid)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if notes: lines.append("Notes: " + notes)
        pg.text = _clean("\n".join(lines))
        m.pages.append(pg)


def _text(data: bytes, m: Material) -> None:
    t = _clean(data.decode("utf-8", errors="replace"))
    chunk, n = [], 1
    for para in t.split("\n"):
        chunk.append(para)
        if sum(len(c) for c in chunk) > 2500:
            m.pages.append(Page(n, "\n".join(chunk))); chunk, n = [], n + 1
    if chunk: m.pages.append(Page(n, "\n".join(chunk)))


def ingest(data: bytes, filename: str) -> Material:
    if not data: raise MaterialError("The file is empty")
    if len(data) > MAX_BYTES: raise MaterialError("Files up to 25 MB are supported")
    ext = Path(filename).suffix.lower()
    kind = KINDS.get(ext)
    if not kind: raise MaterialError("Upload a PDF, PPTX, TXT or MD file")
    if kind == "pdf" and not data.startswith(b"%PDF"): raise MaterialError("This is not a valid PDF")
    if kind == "pptx" and not data.startswith(b"PK"): raise MaterialError("This is not a valid PPTX (old .ppt files: save as .pptx first)")
    mid = hashlib.sha1(data).hexdigest()[:12]
    cached = load(mid)
    if cached: return cached
    d = mdir(mid); figdir = d / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w .()-]+", "", Path(filename).name)[:80] or f"material{ext}"
    m = Material(mid, name, kind)
    if kind == "pdf": _pdf(data, m, figdir)
    elif kind == "pptx": _pptx(data, m, figdir)
    else: _text(data, m)
    if m.chars < 40 and not m.figures:
        raise MaterialError("No readable text found (scanned PDFs need OCR, which is not supported yet)")
    (d / "material.json").write_text(json.dumps(m.to_dict(), ensure_ascii=False), encoding="utf-8")
    return m


def digest(m: Material, pages: list[int] | None = None, budget: int = 24000) -> str:
    """Page-labelled text that fits the prompt budget. Long pages are cut proportionally, never dropped."""
    sel = [p for p in m.pages if (not pages or p.n in pages) and (p.text or p.figures)]
    if not sel: return ""
    label = "Slide" if m.kind == "pptx" else "Page"
    per = max(200, budget // len(sel))
    out = []
    for p in sel:
        t = p.text if len(p.text) <= per else p.text[:per].rsplit(" ", 1)[0] + " …"
        figs = f" [figures: {', '.join(p.figures)}]" if p.figures else ""
        out.append(f"--- {label} {p.n}{figs} ---\n{t}")
    return "\n".join(out)[: budget + 2000]
