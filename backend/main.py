"""
FastAPI Backend for the Handwriting App.

Provides endpoints for:
- Downloading the printable collection grid template
- Uploading a filled grid photo (or generating a realistic demo pack)
- Managing saved handwriting packs & inspecting extracted glyphs
- Detecting lines/margins on blank paper photos
- Rendering realistic handwritten text onto paper with multiply blending
"""

from collections import OrderedDict
import hashlib
import io
import json
import re
import shutil
import socket
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
import cv2
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pypdf import PdfReader
from sqlalchemy.orm import Session, joinedload

from backend.database import Glyph, HandwritingPack, get_db, init_db
from core.diagram_engine import extract_diagram_rgba, generate_handdrawn_figure
from core.grid_extractor import (
    DESCENDERS,
    extract_glyphs_from_grid,
    extract_glyphs_from_ttf,
    generate_demo_filled_grid,
    generate_grid_template,
    generate_grid_template_pdf,
)
from core.io_utils import load_input_image
from core.page_mapper import create_demo_paper, map_paper
from core.renderer import _hex_to_rgb, _load_glyph_bank, render_handwriting_multipage
from core.sample_scanner import DEFAULT_SAMPLE_PROMPT, scan_handwriting_sample

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
GLYPHS_ROOT = DATA_DIR / "glyphs"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"

for d in (DATA_DIR, GLYPHS_ROOT, UPLOADS_DIR, OUTPUTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

init_db()

app = FastAPI(title="InkCraft Handwriting API", version="1.0.0")

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


app.mount("/files/glyphs", CachedStaticFiles(directory=str(GLYPHS_ROOT)), name="glyphs")
app.mount("/files/outputs", CachedStaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")

# In-memory cache for decoded glyph banks so repeated renders skip disk I/O
_GLYPH_BANK_CACHE: dict[str, dict] = {}
# LRU cache for mapped paper geometry (keyed by sha256 + warp_page)
_PAPER_MAP_CACHE: OrderedDict[tuple[str, bool], dict] = OrderedDict()


def _invalidate_pack_cache(pack_id: str) -> None:
    _GLYPH_BANK_CACHE.pop(pack_id, None)


def _get_mapped_paper_cached(paper_path: Path, warp_page: bool) -> dict:
    digest = hashlib.sha256(paper_path.read_bytes()).hexdigest()
    key = (digest, warp_page)
    if key in _PAPER_MAP_CACHE:
        _PAPER_MAP_CACHE.move_to_end(key)
        return _PAPER_MAP_CACHE[key]
    img = load_input_image(paper_path)
    mapped = map_paper(img, warp_page)
    _PAPER_MAP_CACHE[key] = mapped
    if len(_PAPER_MAP_CACHE) > 12:
        _PAPER_MAP_CACHE.popitem(last=False)
    return mapped


def _save_upload(upload: UploadFile, dest: Path) -> Path:
    with dest.open("wb") as f:
        shutil.copyfileobj(upload.file, f)
    return dest


def _serialize_pack(pack: HandwritingPack) -> dict:
    style_dna = None
    if pack.style_dna_json:
        try:
            style_dna = json.loads(pack.style_dna_json)
        except Exception:
            style_dna = None
    return {
        "id": pack.id,
        "name": pack.name,
        "created_at": pack.created_at.isoformat() if pack.created_at else None,
        "glyph_count": len(pack.glyphs),
        "style_dna": style_dna,
        "glyphs": [
            {
                "id": g.id,
                "character": g.character,
                "variation_idx": g.variation_idx,
                "filename": g.filename,
                "url": f"/files/glyphs/{pack.id}/{g.filename}",
                "width": g.width,
                "height": g.height,
                "baseline_offset": g.baseline_offset,
            }
            for g in pack.glyphs
        ],
    }


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/network-info")
def network_info() -> dict:
    """Return the laptop's local LAN IP so Android phones on the same Wi-Fi can connect."""
    lan_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return {"lan_ip": lan_ip, "backend_url": f"http://{lan_ip}:8000"}


@app.get("/api/grid/template")
def download_grid_template():
    template_path = DATA_DIR / "handwriting_grid_template_v2.png"
    if not template_path.exists():
        generate_grid_template(template_path)
    return FileResponse(
        path=str(template_path),
        media_type="image/png",
        filename="handwriting_calibration_grid.png",
    )


@app.get("/api/grid/template.pdf")
def download_grid_template_pdf():
    pdf_path = DATA_DIR / "handwriting_grid_template_v2.pdf"
    if not pdf_path.exists():
        generate_grid_template_pdf(pdf_path)
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename="handwriting_calibration_grid.pdf",
    )


@app.post("/api/packs/demo")
async def create_demo_pack(
    name: str = Form("Demo Ballpoint Pack"),
    db: Session = Depends(get_db),
):
    """Generate a synthetic filled grid and extract a full demo handwriting pack."""
    pack_id = uuid.uuid4().hex[:10]
    demo_grid = UPLOADS_DIR / f"demo_grid_{pack_id}.png"
    pack_dir = GLYPHS_ROOT / pack_id

    await run_in_threadpool(generate_demo_filled_grid, demo_grid)
    extracted = await run_in_threadpool(extract_glyphs_from_grid, demo_grid, pack_dir)

    pack = HandwritingPack(id=pack_id, name=name)
    db.add(pack)
    for item in extracted:
        db.add(Glyph(pack_id=pack_id, **item))
    db.commit()
    db.refresh(pack)
    return _serialize_pack(pack)


@app.post("/api/packs/homemade-apple")
async def create_homemade_apple_pack(
    name: str = Form("Homemade Apple"),
    db: Session = Depends(get_db),
):
    """Create a full 152-glyph handwriting pack from the Homemade Apple font."""
    return await import_google_font_pack(font_input=name, pack_name=name, db=db)


def _download_google_font_ttf(font_input: str, fonts_dir: Path) -> tuple[str, Path]:
    """
    Accept a Google Font name ('Caveat'), specimen URL ('https://fonts.google.com/specimen/Caveat'),
    or CSS/embed snippet ('https://fonts.googleapis.com/css2?family=Homemade+Apple...'),
    fetch its TTF from Google Fonts, and return (display_name, ttf_path).
    """
    raw = font_input.strip()
    if not raw:
        raise ValueError("Please enter a Google Font name or URL.")

    css_url = None
    display_name = raw

    # Case 1: css2 URL inside text/style tag
    m_css = re.search(r"https://fonts\.googleapis\.com/css2\?[^\s'\"\)]+", raw)
    if m_css:
        css_url = m_css.group(0)
        m_fam = re.search(r"family=([^:&]+)", css_url)
        if m_fam:
            display_name = urllib.parse.unquote_plus(m_fam.group(1))
    # Case 2: fonts.google.com/specimen/<Name>
    elif "fonts.google.com/specimen/" in raw:
        part = raw.split("fonts.google.com/specimen/", 1)[1].split("?")[0].split("/")[0]
        display_name = urllib.parse.unquote_plus(part)
        css_url = f"https://fonts.googleapis.com/css2?family={urllib.parse.quote_plus(display_name)}"
    # Case 3: Plain font name
    else:
        display_name = raw
        css_url = f"https://fonts.googleapis.com/css2?family={urllib.parse.quote_plus(display_name)}"

    fonts_dir.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", display_name).strip("_") or "GoogleFont"
    ttf_path = fonts_dir / f"{safe_slug}.ttf"

    if not ttf_path.exists():
        try:
            css_text = urllib.request.urlopen(css_url, timeout=15).read().decode("utf-8")
        except Exception as exc:
            raise ValueError(f"Could not find Google Font '{display_name}': {exc}") from exc

        m_ttf = re.search(r"url\((https://[^\)]+\.ttf)\)", css_text)
        if not m_ttf:
            raise ValueError(f"No downloadable .ttf found for '{display_name}'.")
        urllib.request.urlretrieve(m_ttf.group(1), ttf_path)

    return display_name, ttf_path


@app.post("/api/packs/google-font")
async def import_google_font_pack(
    font_input: str = Form(...),
    pack_name: str = Form(""),
    db: Session = Depends(get_db),
):
    """Import any Google Font (by name, URL, or @import snippet) as a 152-glyph handwriting pack."""
    try:
        display_name, ttf_path = await run_in_threadpool(
            _download_google_font_ttf, font_input, DATA_DIR / "fonts"
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    final_name = pack_name.strip() or display_name
    pack_id = uuid.uuid4().hex[:10]
    pack_dir = GLYPHS_ROOT / pack_id
    extracted = await run_in_threadpool(extract_glyphs_from_ttf, ttf_path, pack_dir)

    pack = HandwritingPack(id=pack_id, name=final_name)
    db.add(pack)
    for item in extracted:
        db.add(Glyph(pack_id=pack_id, **item))
    db.commit()
    db.refresh(pack)
    return _serialize_pack(pack)


@app.post("/api/packs/upload")
async def upload_filled_grid(
    name: str = Form("My Handwriting"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload a filled handwriting grid photo and extract transparent glyphs."""
    pack_id = uuid.uuid4().hex[:10]
    ext = Path(file.filename or "grid.png").suffix or ".png"
    grid_path = UPLOADS_DIR / f"grid_{pack_id}{ext}"
    pack_dir = GLYPHS_ROOT / pack_id

    _save_upload(file, grid_path)
    try:
        extracted = await run_in_threadpool(extract_glyphs_from_grid, grid_path, pack_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not extracted:
        raise HTTPException(
            status_code=400,
            detail="No characters could be extracted. Ensure the grid is well-lit and clearly framed.",
        )

    pack = HandwritingPack(id=pack_id, name=name)
    db.add(pack)
    for item in extracted:
        db.add(Glyph(pack_id=pack_id, **item))
    db.commit()
    db.refresh(pack)
    return _serialize_pack(pack)


@app.post("/api/packs/scan-sample")
async def scan_sample_pack(
    name: str = Form("My Cloned Handwriting"),
    transcript: str = Form(DEFAULT_SAMPLE_PROMPT),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Scan a freeform handwriting photo, match against transcript, and clone the style."""
    pack_id = uuid.uuid4().hex[:10]
    ext = Path(file.filename or "sample.png").suffix or ".png"
    sample_path = UPLOADS_DIR / f"sample_{pack_id}{ext}"
    pack_dir = GLYPHS_ROOT / pack_id

    _save_upload(file, sample_path)
    try:
        extracted, style_dna = await run_in_threadpool(
            scan_handwriting_sample, sample_path, transcript, pack_dir
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not extracted:
        raise HTTPException(
            status_code=400,
            detail="Could not extract characters from sample. Ensure clear ink contrast.",
        )

    pack = HandwritingPack(id=pack_id, name=name, style_dna_json=json.dumps(style_dna))
    db.add(pack)
    for item in extracted:
        db.add(Glyph(pack_id=pack_id, **item))
    db.commit()
    db.refresh(pack)
    return _serialize_pack(pack)


@app.post("/api/packs/{pack_id}/scan-more")
async def scan_more_into_pack(
    pack_id: str,
    transcript: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Scan an additional handwriting photo and merge new variations into an existing pack."""
    pack = db.query(HandwritingPack).filter(HandwritingPack.id == pack_id).first()
    if not pack:
        raise HTTPException(status_code=404, detail="Handwriting pack not found")

    existing_counts: dict[str, int] = {}
    for g in pack.glyphs:
        existing_counts[g.character] = max(existing_counts.get(g.character, 0), g.variation_idx + 1)

    ext = Path(file.filename or "sample.png").suffix or ".png"
    sample_path = UPLOADS_DIR / f"sample_{pack_id}_{uuid.uuid4().hex[:6]}{ext}"
    pack_dir = GLYPHS_ROOT / pack_id

    _save_upload(file, sample_path)
    try:
        extracted, style_dna = await run_in_threadpool(
            scan_handwriting_sample, sample_path, transcript, pack_dir, existing_counts, 5
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    for item in extracted:
        db.add(Glyph(pack_id=pack_id, **item))
    pack.style_dna_json = json.dumps(style_dna)
    db.commit()
    db.refresh(pack)
    _invalidate_pack_cache(pack_id)
    return _serialize_pack(pack)


@app.get("/api/packs")
def list_packs(db: Session = Depends(get_db)):
    packs = (
        db.query(HandwritingPack)
        .options(joinedload(HandwritingPack.glyphs))
        .order_by(HandwritingPack.created_at.desc())
        .all()
    )
    return [_serialize_pack(p) for p in packs]


@app.get("/api/packs/{pack_id}")
def get_pack(pack_id: str, db: Session = Depends(get_db)):
    pack = (
        db.query(HandwritingPack)
        .options(joinedload(HandwritingPack.glyphs))
        .filter(HandwritingPack.id == pack_id)
        .first()
    )
    if not pack:
        raise HTTPException(status_code=404, detail="Handwriting pack not found")
    return _serialize_pack(pack)


@app.delete("/api/packs/{pack_id}")
def delete_pack(pack_id: str, db: Session = Depends(get_db)):
    pack = db.query(HandwritingPack).filter(HandwritingPack.id == pack_id).first()
    if not pack:
        raise HTTPException(status_code=404, detail="Handwriting pack not found")
    db.delete(pack)
    db.commit()
    _invalidate_pack_cache(pack_id)
    shutil.rmtree(GLYPHS_ROOT / pack_id, ignore_errors=True)
    return {"deleted": pack_id}


@app.patch("/api/packs/{pack_id}/glyphs/{glyph_id}")
def relabel_glyph(
    pack_id: str,
    glyph_id: int,
    character: str = Form(...),
    db: Session = Depends(get_db),
):
    """Correct a mislabeled glyph character in the review interface."""
    glyph = (
        db.query(Glyph)
        .filter(Glyph.id == glyph_id, Glyph.pack_id == pack_id)
        .first()
    )
    if not glyph:
        raise HTTPException(status_code=404, detail="Glyph not found")
    ch = character.strip()
    if len(ch) != 1:
        raise HTTPException(status_code=400, detail="Character must be a single character.")
    glyph.character = ch
    glyph.baseline_offset = int(round(glyph.height * 0.35)) if ch in DESCENDERS else 0
    db.commit()
    db.refresh(glyph)
    _invalidate_pack_cache(pack_id)
    return {
        "id": glyph.id,
        "character": glyph.character,
        "baseline_offset": glyph.baseline_offset,
    }


@app.delete("/api/packs/{pack_id}/glyphs/{glyph_id}")
def delete_glyph(pack_id: str, glyph_id: int, db: Session = Depends(get_db)):
    """Remove a noisy or unwanted glyph crop from a pack."""
    glyph = (
        db.query(Glyph)
        .filter(Glyph.id == glyph_id, Glyph.pack_id == pack_id)
        .first()
    )
    if not glyph:
        raise HTTPException(status_code=404, detail="Glyph not found")
    img_path = GLYPHS_ROOT / pack_id / glyph.filename
    img_path.unlink(missing_ok=True)
    db.delete(glyph)
    db.commit()
    _invalidate_pack_cache(pack_id)
    return {"deleted_glyph": glyph_id}


@app.post("/api/paper/detect")
async def detect_paper_lines(
    use_demo_paper: bool = Form(False),
    paper_style: str = Form("college_ruled"),
    warp_page: bool = Form(False),
    file: UploadFile | None = File(None),
):
    """Detect horizontal lines, spacing, and left margin on a blank paper photo."""
    job_id = uuid.uuid4().hex[:10]
    if use_demo_paper or file is None:
        safe_style = paper_style if paper_style in ("college_ruled", "plain", "graph") else "college_ruled"
        paper_path = UPLOADS_DIR / f"demo_paper_{safe_style}.png"
        if not paper_path.exists():
            await run_in_threadpool(create_demo_paper, paper_path, safe_style)
    else:
        ext = Path(file.filename or "paper.png").suffix or ".png"
        paper_path = UPLOADS_DIR / f"paper_{job_id}{ext}"
        _save_upload(file, paper_path)

    try:
        mapped = await run_in_threadpool(_get_mapped_paper_cached, paper_path, warp_page)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    preview_name = f"lines_{job_id}.png"
    cv2.imwrite(str(OUTPUTS_DIR / preview_name), mapped["annotated"])

    return {
        "was_warped": mapped["was_warped"],
        "lines_detected": len(mapped["line_ys"]),
        "avg_spacing": round(mapped["avg_spacing"], 1),
        "left_margin_x": mapped["left_margin_x"],
        "margin_detected": mapped["margin_detected"],
        "preview_url": f"/files/outputs/{preview_name}",
    }


def _extract_pdf_bytes(raw_bytes: bytes) -> tuple[int, str]:
    reader = PdfReader(io.BytesIO(raw_bytes))
    pages_text: list[str] = []
    for page in reader.pages:
        extracted = (page.extract_text() or "").strip()
        if extracted:
            pages_text.append(extracted)
    return len(reader.pages), "\n\n".join(pages_text)


def _extract_docx_bytes(raw_bytes: bytes) -> tuple[int, str]:
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []
    for para in root.findall(".//w:p", ns):
        texts = [t.text for t in para.findall(".//w:t", ns) if t.text]
        if texts:
            paragraphs.append("".join(texts))
    return 1, "\n".join(paragraphs)


@app.post("/api/text/extract-doc")
@app.post("/api/text/extract-pdf")
async def extract_doc_text(file: UploadFile = File(...)):
    """Extract selectable text from an uploaded PDF, DOCX, or TXT/MD file."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    filename = file.filename or "document.pdf"
    ext = Path(filename).suffix.lower()
    try:
        if ext == ".pdf":
            page_count, extracted_text = await run_in_threadpool(_extract_pdf_bytes, raw_bytes)
        elif ext == ".docx":
            page_count, extracted_text = await run_in_threadpool(_extract_docx_bytes, raw_bytes)
        elif ext in (".txt", ".md"):
            page_count = 1
            extracted_text = raw_bytes.decode("utf-8", errors="replace").strip()
        else:
            raise HTTPException(status_code=400, detail="Unsupported file type. Use PDF, DOCX, or TXT.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read file: {exc}") from exc

    if not extracted_text.strip():
        raise HTTPException(
            status_code=400,
            detail="No selectable text found in this document.",
        )

    return {
        "filename": filename,
        "page_count": page_count,
        "text": extracted_text,
        "char_count": len(extracted_text),
    }


@app.post("/api/diagrams/scan")
async def scan_diagram(
    ink_color: str = Form("#1A3A8A"),
    crop_x: float | None = Form(None),
    crop_y: float | None = Form(None),
    crop_w: float | None = Form(None),
    crop_h: float | None = Form(None),
    file: UploadFile = File(...),
):
    """Scan a hand-drawn diagram from a photo or PDF, remove lines/shadows, export RGBA."""
    diag_id = f"diag_{uuid.uuid4().hex[:10]}"
    ext = Path(file.filename or "diagram.png").suffix or ".png"
    src_path = UPLOADS_DIR / f"{diag_id}{ext}"
    _save_upload(file, src_path)

    crop_pct = (
        (crop_x, crop_y, crop_w, crop_h)
        if None not in (crop_x, crop_y, crop_w, crop_h)
        else None
    )
    try:
        diag_pil = await run_in_threadpool(
            extract_diagram_rgba, src_path, _hex_to_rgb(ink_color), crop_pct
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    out_name = f"{diag_id}.png"
    diag_pil.save(str(OUTPUTS_DIR / out_name), format="PNG")
    return {
        "diagram_id": diag_id,
        "preview_url": f"/files/outputs/{out_name}",
        "width": diag_pil.width,
        "height": diag_pil.height,
    }


def _get_cached_bank(pack: HandwritingPack) -> dict:
    bank = _GLYPH_BANK_CACHE.get(pack.id)
    if bank is None:
        records = [
            {
                "character": g.character,
                "variation_idx": g.variation_idx,
                "filename": g.filename,
                "baseline_offset": g.baseline_offset,
            }
            for g in pack.glyphs
        ]
        bank = _load_glyph_bank(GLYPHS_ROOT / pack.id, records)
        _GLYPH_BANK_CACHE[pack.id] = bank
    return bank


@app.post("/api/diagrams/generate")
async def generate_diagram(
    pack_id: str = Form(...),
    kind: str = Form("flowchart"),
    spec: str = Form("input -> process -> output"),
    ink_color: str = Form("#1A3A8A"),
    db: Session = Depends(get_db),
):
    """Generate a sketchy hand-drawn figure with cloned handwriting labels."""
    pack = db.query(HandwritingPack).filter(HandwritingPack.id == pack_id).first()
    if not pack:
        raise HTTPException(status_code=404, detail="Handwriting pack not found")

    bank = await run_in_threadpool(_get_cached_bank, pack)
    diag_pil = await run_in_threadpool(
        generate_handdrawn_figure, kind, spec, bank, _hex_to_rgb(ink_color)
    )
    diag_id = f"diag_{uuid.uuid4().hex[:10]}"
    out_name = f"{diag_id}.png"
    diag_pil.save(str(OUTPUTS_DIR / out_name), format="PNG")
    return {
        "diagram_id": diag_id,
        "preview_url": f"/files/outputs/{out_name}",
        "width": diag_pil.width,
        "height": diag_pil.height,
    }


@app.post("/api/render")
async def render_text_on_paper(
    pack_id: str = Form(...),
    text: str = Form(...),
    ink_color: str = Form("#1A3A8A"),
    jitter: float = Form(0.55),
    letter_scale: float = Form(1.0),
    word_spacing: float = Form(1.0),
    letter_spacing: float = Form(1.0),
    slant_deg: float = Form(0.0),
    baseline_shift: int = Form(0),
    ink_opacity: float = Form(1.0),
    margin_offset: int = Form(0),
    skip_top_lines: int = Form(0),
    scan_shadow: bool = Form(False),
    show_page_numbers: bool = Form(False),
    format_headings: bool = Form(True),
    warp_page: bool = Form(False),
    use_demo_paper: bool = Form(False),
    paper_style: str = Form("college_ruled"),
    diagram_id: str | None = Form(None),
    diagram_lines_span: int = Form(6),
    diagram_align: str = Form("center"),
    file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """Render handwritten text onto blank paper using extracted glyphs + multiply blend."""
    pack = db.query(HandwritingPack).filter(HandwritingPack.id == pack_id).first()
    if not pack:
        raise HTTPException(status_code=404, detail="Handwriting pack not found")

    job_id = uuid.uuid4().hex[:10]
    if use_demo_paper or file is None:
        safe_style = paper_style if paper_style in ("college_ruled", "plain", "graph") else "college_ruled"
        paper_path = UPLOADS_DIR / f"demo_paper_{safe_style}.png"
        if not paper_path.exists():
            await run_in_threadpool(create_demo_paper, paper_path, safe_style)
    else:
        ext = Path(file.filename or "paper.png").suffix or ".png"
        paper_path = UPLOADS_DIR / f"paper_{job_id}{ext}"
        _save_upload(file, paper_path)

    try:
        mapped = await run_in_threadpool(_get_mapped_paper_cached, paper_path, warp_page)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    bank = await run_in_threadpool(_get_cached_bank, pack)
    glyph_records = [
        {
            "character": g.character,
            "variation_idx": g.variation_idx,
            "filename": g.filename,
            "baseline_offset": g.baseline_offset,
        }
        for g in pack.glyphs
    ]

    diagram_pil = None
    if diagram_id:
        diag_path = OUTPUTS_DIR / f"{diagram_id}.png"
        if diag_path.exists():
            diagram_pil = Image.open(diag_path).convert("RGBA")

    pages_pil, stats = await run_in_threadpool(
        render_handwriting_multipage,
        mapped["image"],
        mapped["line_ys"],
        mapped["avg_spacing"],
        mapped["left_margin_x"],
        text,
        GLYPHS_ROOT / pack_id,
        glyph_records,
        ink_color,
        jitter,
        letter_scale,
        word_spacing,
        letter_spacing,
        slant_deg,
        baseline_shift,
        ink_opacity,
        margin_offset,
        skip_top_lines,
        scan_shadow,
        show_page_numbers,
        format_headings,
        diagram_pil,
        diagram_lines_span,
        diagram_align,
        bank,
    )

    pages_out = []
    for idx, page_img in enumerate(pages_pil, start=1):
        out_name = f"render_{job_id}_p{idx}.png"
        out_path = OUTPUTS_DIR / out_name
        page_img.save(str(out_path), format="PNG")
        pages_out.append(
            {
                "page": idx,
                "output_url": f"/files/outputs/{out_name}",
                "download_name": f"handwritten_{job_id}_page{idx}.png",
            }
        )

    pdf_name = f"render_{job_id}.pdf"
    pdf_path = OUTPUTS_DIR / pdf_name
    pages_pil[0].save(
        str(pdf_path),
        format="PDF",
        resolution=150.0,
        save_all=True,
        append_images=pages_pil[1:],
    )

    return {
        "output_url": pages_out[0]["output_url"],
        "download_name": pages_out[0]["download_name"],
        "pdf_url": f"/files/outputs/{pdf_name}",
        "pdf_download_name": f"handwritten_{job_id}.pdf",
        "pages": pages_out,
        "was_warped": mapped["was_warped"],
        "avg_spacing": round(mapped["avg_spacing"], 1),
        "left_margin_x": mapped["left_margin_x"],
        **stats,
    }
