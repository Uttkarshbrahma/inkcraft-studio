"""
Step 1-5: Calibration Grid Generator & Glyph Extractor.

Follows the Technical Implementation Guide:
- Full coverage: A-Z, a-z, 0-9, and essential punctuation/symbols (76 chars x 2 variations = 152 cells)
- Light blue-gray grid lines for clean ink separation
- Printable A4 PNG & 300-DPI PDF calibration sheets
- 300-DPI PDF or photo loading via core.io_utils.load_input_image
- 12% inner margin crop per cell + adaptive thresholding + RGBA extraction
- Baseline alignment metrics (0.35 for descenders) & metadata.json export
"""

import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core.io_utils import load_input_image

CHARACTERS = list(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    "0123456789"
    ".,?!'\"-():;/+="
)
VARIATIONS_PER_CHAR = 2
GRID_COLS = 12
GRID_ROWS = 13

# Printable A4-like high-res dimensions
TEMPLATE_W = 2480
TEMPLATE_H = 3100
MARGIN_X = 120
MARGIN_Y = 180
CELL_W = (TEMPLATE_W - 2 * MARGIN_X) // GRID_COLS
CELL_H = (TEMPLATE_H - 2 * MARGIN_Y) // GRID_ROWS
MARKER_SIZE = 48

DESCENDERS = set("gjpqy,")


def get_grid_slots() -> list[tuple[str, int, int, int]]:
    """Return list of (char, variation_idx, row, col) for all 152 cells."""
    slots: list[tuple[str, int, int, int]] = []
    idx = 0
    for ch in CHARACTERS:
        for var in range(VARIATIONS_PER_CHAR):
            row = idx // GRID_COLS
            col = idx % GRID_COLS
            slots.append((ch, var, row, col))
            idx += 1
    return slots


def _draw_corner_markers(img: np.ndarray) -> None:
    """Draw 4 high-contrast finder markers at the outer grid corners."""
    x0, y0 = MARGIN_X - MARKER_SIZE - 18, MARGIN_Y - MARKER_SIZE - 18
    x1, y1 = MARGIN_X + GRID_COLS * CELL_W + 18, MARGIN_Y + GRID_ROWS * CELL_H + 18
    for cx, cy in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]:
        cv2.rectangle(img, (cx, cy), (cx + MARKER_SIZE, cy + MARKER_SIZE), (20, 20, 20), -1)
        pad = 13
        cv2.rectangle(
            img,
            (cx + pad, cy + pad),
            (cx + MARKER_SIZE - pad, cy + MARKER_SIZE - pad),
            (255, 255, 255),
            -1,
        )
        pad2 = 21
        cv2.rectangle(
            img,
            (cx + pad2, cy + pad2),
            (cx + MARKER_SIZE - pad2, cy + MARKER_SIZE - pad2),
            (20, 20, 20),
            -1,
        )


def generate_grid_template(output_path: Path) -> Path:
    """Generate a printable calibration grid PNG (A-Z, a-z, 0-9, symbols, 2x variations)."""
    img = np.full((TEMPLATE_H, TEMPLATE_W, 3), 255, dtype=np.uint8)
    _draw_corner_markers(img)

    cv2.putText(
        img,
        "HANDWRITING CALIBRATION SHEET (A-Z, a-z, 0-9, symbols) - Use dark pen, stay inside boxes",
        (MARGIN_X, 90),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.05,
        (55, 65, 85),
        2,
        cv2.LINE_AA,
    )

    for ch, var, row, col in get_grid_slots():
        x = MARGIN_X + col * CELL_W
        y = MARGIN_Y + row * CELL_H

        # Faint blue-gray grid borders so thresholding separates dark ink cleanly
        cv2.rectangle(img, (x, y), (x + CELL_W, y + CELL_H), (222, 208, 195), 2)

        label = f"{ch} ({var + 1})"
        cv2.putText(
            img,
            label,
            (x + 10, y + 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.72,
            (165, 145, 130),
            2,
            cv2.LINE_AA,
        )

        base_y = y + int(CELL_H * 0.76)
        cv2.line(img, (x + 16, base_y), (x + CELL_W - 16, base_y), (235, 228, 220), 1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), img)
    return output_path


def generate_grid_template_pdf(output_path: Path) -> Path:
    """Generate a printable 300-DPI A4 calibration PDF."""
    png_tmp = output_path.with_suffix(".tmp.png")
    generate_grid_template(png_tmp)
    pil_img = Image.open(png_tmp).convert("RGB")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(output_path), format="PDF", resolution=300.0)
    png_tmp.unlink(missing_ok=True)
    return output_path


def generate_demo_filled_grid(output_path: Path) -> Path:
    """Generate a realistic synthetic filled calibration grid for instant testing."""
    template_path = output_path.with_name("_temp_template.png")
    generate_grid_template(template_path)
    pil_img = Image.open(template_path).convert("RGB")

    font_candidates = [
        "C:/Windows/Fonts/segoesc.ttf",
        "C:/Windows/Fonts/segoepr.ttf",
        "C:/Windows/Fonts/comic.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    font_path = next((p for p in font_candidates if Path(p).exists()), None)
    rng = np.random.default_rng(123)

    for ch, var, row, col in get_grid_slots():
        x = MARGIN_X + col * CELL_W
        y = MARGIN_Y + row * CELL_H

        size = int(rng.integers(88, 102))
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()

        patch = Image.new("RGBA", (CELL_W, CELL_H), (0, 0, 0, 0))
        p_draw = ImageDraw.Draw(patch)
        jitter_x = int(rng.integers(-6, 7))
        jitter_y = int(rng.integers(-5, 6))
        ink = (25, 42, 110, 245)

        p_draw.text((CELL_W // 2 - 26 + jitter_x, int(CELL_H * 0.25) + jitter_y), ch, fill=ink, font=font)
        angle = float(rng.uniform(-4.0, 4.0))
        rotated = patch.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)
        pil_img.paste(rotated, (x, y), rotated)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(output_path))
    template_path.unlink(missing_ok=True)
    return output_path


def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def align_grid_photo(image: np.ndarray) -> np.ndarray:
    """Detect outer grid rectangle and perspective-warp to (TEMPLATE_W, TEMPLATE_H)."""
    h, w = image.shape[:2]
    if (w, h) == (TEMPLATE_W, TEMPLATE_H):
        return image

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 140)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    for cnt in contours[:5]:
        if cv2.contourArea(cnt) < 0.2 * w * h:
            break
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4:
            src = _order_points(approx.reshape(4, 2).astype(np.float32))
            dst = np.array(
                [
                    [MARGIN_X, MARGIN_Y],
                    [MARGIN_X + GRID_COLS * CELL_W, MARGIN_Y],
                    [MARGIN_X + GRID_COLS * CELL_W, MARGIN_Y + GRID_ROWS * CELL_H],
                    [MARGIN_X, MARGIN_Y + GRID_ROWS * CELL_H],
                ],
                dtype=np.float32,
            )
            matrix = cv2.getPerspectiveTransform(src, dst)
            return cv2.warpPerspective(image, matrix, (TEMPLATE_W, TEMPLATE_H))

    return cv2.resize(image, (TEMPLATE_W, TEMPLATE_H), interpolation=cv2.INTER_AREA)


def save_metadata_json(output_dir: Path, extracted: list[dict]) -> Path:
    """Write metadata.json mapping each character to its files, baseline_offset, and scale."""
    meta: dict[str, dict] = {}
    for item in extracted:
        ch = item["character"]
        entry = meta.setdefault(
            ch,
            {
                "files": [],
                "baseline_offset": 0.35 if ch in DESCENDERS else 0.0,
                "scale": 1.0 if ch.isupper() or ch.isdigit() else 0.75,
            },
        )
        entry["files"].append(item["filename"])
    meta_path = output_dir / "metadata.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta_path


def extract_glyphs_from_grid(image_path: Path, output_dir: Path) -> list[dict]:
    """
    Extract all character cells from a filled calibration grid (photo or PDF),
    apply 12% inner margin crop, remove background, export RGBA PNGs + metadata.json.
    """
    image = load_input_image(image_path)
    aligned = align_grid_photo(image)
    output_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[dict] = []

    pad_x = int(CELL_W * 0.12)
    pad_y_top = max(40, int(CELL_H * 0.18))
    pad_y_bot = int(CELL_H * 0.10)

    for ch, var, row, col in get_grid_slots():
        x = MARGIN_X + col * CELL_W
        y = MARGIN_Y + row * CELL_H

        crop = aligned[y + pad_y_top : y + CELL_H - pad_y_bot, x + pad_x : x + CELL_W - pad_x]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)

        bg = cv2.GaussianBlur(gray, (51, 51), 0)
        norm = cv2.divide(gray, bg, scale=255)

        mask = cv2.adaptiveThreshold(
            norm,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            25,
            14,
        )
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

        coords = cv2.findNonZero(mask)
        if coords is None:
            continue

        bx, by, bw, bh = cv2.boundingRect(coords)
        if bw < 4 or bh < 4:
            continue

        pad = 2
        x0 = max(0, bx - pad)
        y0 = max(0, by - pad)
        x1 = min(crop.shape[1], bx + bw + pad)
        y1 = min(crop.shape[0], by + bh + pad)

        glyph_bgr = crop[y0:y1, x0:x1]
        glyph_alpha = mask[y0:y1, x0:x1]

        rgba = np.zeros((glyph_alpha.shape[0], glyph_alpha.shape[1], 4), dtype=np.uint8)
        rgba[:, :, :3] = glyph_bgr
        rgba[:, :, 3] = glyph_alpha

        safe_name = f"ord_{ord(ch)}_v{var}.png"
        cv2.imwrite(str(output_dir / safe_name), rgba)

        # Step 5: 0.35 baseline offset for descenders (g, j, p, q, y, ,)
        baseline_offset = int(round(rgba.shape[0] * 0.35)) if ch in DESCENDERS else 0

        extracted.append(
            {
                "character": ch,
                "variation_idx": var,
                "filename": safe_name,
                "width": int(rgba.shape[1]),
                "height": int(rgba.shape[0]),
                "baseline_offset": baseline_offset,
            }
        )

    save_metadata_json(output_dir, extracted)
    return extracted


def extract_glyphs_from_ttf(font_path: Path, output_dir: Path) -> list[dict]:
    """
    Generate a full transparent RGBA glyph pack (2 variations per character)
    directly from a handwriting .ttf font such as HomemadeApple-Regular.ttf.
    """
    if not font_path.exists():
        raise FileNotFoundError(f"Font file not found: {font_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[dict] = []
    rng = np.random.default_rng(77)

    for ch in CHARACTERS:
        for var in range(VARIATIONS_PER_CHAR):
            size = int(rng.integers(76, 86))
            font = ImageFont.truetype(str(font_path), size)
            patch = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
            p_draw = ImageDraw.Draw(patch)
            p_draw.text((40, 40), ch, fill=(25, 42, 110, 255), font=font)

            angle = float(rng.uniform(-2.5, 2.5))
            rotated = patch.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)
            bbox = rotated.getbbox()
            if not bbox:
                continue

            pad = 2
            x0 = max(0, bbox[0] - pad)
            y0 = max(0, bbox[1] - pad)
            x1 = min(rotated.width, bbox[2] + pad)
            y1 = min(rotated.height, bbox[3] + pad)
            glyph_pil = rotated.crop((x0, y0, x1, y1))

            safe_name = f"ord_{ord(ch)}_v{var}.png"
            glyph_pil.save(str(output_dir / safe_name), format="PNG")

            baseline_offset = int(round(glyph_pil.height * 0.35)) if ch in DESCENDERS else 0
            extracted.append(
                {
                    "character": ch,
                    "variation_idx": var,
                    "filename": safe_name,
                    "width": glyph_pil.width,
                    "height": glyph_pil.height,
                    "baseline_offset": baseline_offset,
                }
            )

    save_metadata_json(output_dir, extracted)
    return extracted
