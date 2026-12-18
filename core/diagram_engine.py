"""
Steps 9 & 10: Hand-Drawn Diagram Scanner & Programmatic Sketchy Figure Generator.

Step 9 (Scan & Clone):
- Loads photo or 300-DPI PDF via core.io_utils.load_input_image
- Auto-detects figure region via morphological dilation (15x15) or applies user crop
- Removes shadows (adaptive threshold), faint blue/gray lines (HSV + 45x1 open),
  and dust specks (2x2 open), returning a clean transparent RGBA image.

Step 10 (Programmatic Hand-Drawn Figures):
- Wobbly Line Subdivision (8-12px steps, perpendicular jitter)
- Double-Pass Sketch Effect (second faint pass at 35% opacity)
- Cloned Text Labels rendered using the user's extracted glyph bank
"""

import math
from pathlib import Path
import random
import cv2
import numpy as np
from PIL import Image, ImageDraw

from core.io_utils import load_input_image


def extract_diagram_rgba(
    image_path: Path,
    ink_rgb: tuple[int, int, int] = (26, 58, 138),
    crop_pct: tuple[float, float, float, float] | None = None,
) -> Image.Image:
    """
    Extract a hand-drawn diagram from a photo or PDF, remove notebook lines
    and shadows, and return a transparent RGBA PIL Image.
    """
    bgr = load_input_image(image_path)
    h_full, w_full = bgr.shape[:2]

    if crop_pct is not None:
        xp, yp, wp, hp = crop_pct
        x0 = max(0, min(w_full - 10, int(w_full * xp / 100.0)))
        y0 = max(0, min(h_full - 10, int(h_full * yp / 100.0)))
        x1 = max(x0 + 10, min(w_full, int(w_full * (xp + wp) / 100.0)))
        y1 = max(y0 + 10, min(h_full, int(h_full * (yp + hp) / 100.0)))
        region = bgr[y0:y1, x0:x1]
    else:
        region = _auto_isolate_figure(bgr)

    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    bg = cv2.GaussianBlur(gray, (51, 51), 0)
    norm = cv2.divide(gray, bg, scale=255)

    thresh = cv2.adaptiveThreshold(
        norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 12
    )

    # Remove faint blue/gray notebook lines via HSV saturation/value check when colored
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    # Light blue ruled lines typically have hue 85..135 and higher brightness (V > 130)
    blue_line_mask = cv2.inRange(hsv, (85, 25, 130), (135, 200, 255))
    thresh = cv2.subtract(thresh, blue_line_mask)

    # Morphological opening ONLY for full-width ruled lines (>= 55% of region width)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(120, int(region.shape[1] * 0.55)), 1))
    detected_h = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel, iterations=1)
    no_lines = cv2.subtract(thresh, detected_h)

    # Remove tiny dust specks
    clean_mask = cv2.morphologyEx(no_lines, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

    coords = cv2.findNonZero(clean_mask)
    if coords is None:
        raise ValueError("No diagram strokes detected in the selected region.")

    bx, by, bw, bh = cv2.boundingRect(coords)
    pad = 4
    x0 = max(0, bx - pad)
    y0 = max(0, by - pad)
    x1 = min(clean_mask.shape[1], bx + bw + pad)
    y1 = min(clean_mask.shape[0], by + bh + pad)
    cropped = clean_mask[y0:y1, x0:x1]

    rgba = np.zeros((cropped.shape[0], cropped.shape[1], 4), dtype=np.uint8)
    rgba[:, :, 0] = ink_rgb[0]
    rgba[:, :, 1] = ink_rgb[1]
    rgba[:, :, 2] = ink_rgb[2]
    rgba[:, :, 3] = cropped
    return Image.fromarray(rgba, mode="RGBA")


def _auto_isolate_figure(bgr: np.ndarray) -> np.ndarray:
    """Use morphological dilation to locate the combined bounding box of the figure."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    thresh = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 12
    )
    # Strip only full-width horizontal ruled lines (>= 55% width)
    h_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(120, int(w * 0.55)), 1))
    thresh = cv2.subtract(thresh, cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_k))

    dilated = cv2.dilate(thresh, np.ones((21, 21), np.uint8), iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    valid = [c for c in contours if cv2.contourArea(c) >= 0.005 * w * h]
    if not valid:
        return bgr

    xs, ys, x2s, y2s = [], [], [], []
    for c in valid:
        bx, by, bw, bh = cv2.boundingRect(c)
        xs.append(bx)
        ys.append(by)
        x2s.append(bx + bw)
        y2s.append(by + bh)
    pad = 12
    return bgr[
        max(0, min(ys) - pad) : min(h, max(y2s) + pad),
        max(0, min(xs) - pad) : min(w, max(x2s) + pad),
    ]


def draw_handwritten_line(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int, int],
    width: int = 3,
    jitter: float = 1.2,
    double_pass: bool = True,
    rng: random.Random | None = None,
) -> None:
    """Draw a wobbly, natural pen line with optional double-pass sketch effect."""
    r = rng or random
    x1, y1 = p1
    x2, y2 = p2
    dist = math.hypot(x2 - x1, y2 - y1)
    if dist < 1:
        return
    steps = max(2, int(dist / 10))
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = x1 + (x2 - x1) * t
        y = y1 + (y2 - y1) * t
        if 0 < i < steps:
            x += r.uniform(-jitter, jitter)
            y += r.uniform(-jitter, jitter)
        pts.append((x, y))
    draw.line(pts, fill=color, width=width, joint="curve")

    if double_pass:
        faint_color = (color[0], color[1], color[2], int(color[3] * 0.35))
        pts2 = [(px + r.uniform(-1.5, 1.5), py + r.uniform(-1.5, 1.5)) for px, py in pts]
        draw.line(pts2, fill=faint_color, width=max(1, width - 1), joint="curve")


def _draw_wobbly_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    color: tuple[int, int, int, int],
    width: int = 3,
    rng: random.Random | None = None,
) -> None:
    x0, y0, x1, y1 = box
    draw_handwritten_line(draw, (x0, y0), (x1, y0), color, width, 1.2, True, rng)
    draw_handwritten_line(draw, (x1, y0), (x1, y1), color, width, 1.2, True, rng)
    draw_handwritten_line(draw, (x1, y1), (x0, y1), color, width, 1.2, True, rng)
    draw_handwritten_line(draw, (x0, y1), (x0, y0), color, width, 1.2, True, rng)


def _draw_wobbly_arrow(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int, int],
    width: int = 3,
    rng: random.Random | None = None,
) -> None:
    draw_handwritten_line(draw, p1, p2, color, width, 1.0, True, rng)
    angle = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    head_len = 14
    for delta in (2.55, -2.55):
        hx = p2[0] + head_len * math.cos(angle + delta)
        hy = p2[1] + head_len * math.sin(angle + delta)
        draw_handwritten_line(draw, p2, (hx, hy), color, width, 0.7, False, rng)


def _render_cloned_label(
    canvas: Image.Image,
    text: str,
    center_xy: tuple[float, float],
    glyph_bank: dict[str, list[dict]],
    ink_rgb: tuple[int, int, int],
    target_h: float,
    rng: random.Random,
    max_width: float | None = None,
) -> None:
    """Render a label inside a diagram using the user's own cloned glyph bank."""
    if not text or not glyph_bank:
        return
    ref_chars = [ch for ch in "acemnorsuvwxz" if ch in glyph_bank]
    ref_heights = [g["image"].height for ch in ref_chars for g in glyph_bank[ch]]
    if not ref_heights:
        ref_heights = [g["image"].height for gs in glyph_bank.values() for g in gs]
    ref_h = float(np.median(ref_heights)) if ref_heights else 40.0

    # Measure width at target_h, then shrink proportionally if it exceeds max_width
    def build_patches(h_px: float) -> list[tuple[Image.Image | None, int, float]]:
        sc = h_px / max(1.0, ref_h)
        out: list[tuple[Image.Image | None, int, float]] = []
        for ch in text:
            if ch == " ":
                out.append((None, 0, h_px * 0.55))
                continue
            lookup = ch if ch in glyph_bank else ch.lower()
            if lookup not in glyph_bank:
                out.append((None, 0, h_px * 0.45))
                continue
            chosen = rng.choice(glyph_bank[lookup])
            g_img: Image.Image = chosen["image"]
            nw = max(2, int(round(g_img.width * sc)))
            nh = max(2, int(round(g_img.height * sc)))
            resized = g_img.resize((nw, nh), Image.Resampling.LANCZOS)
            rotated = resized.rotate(rng.uniform(-2.0, 2.0), resample=Image.Resampling.BICUBIC, expand=True)

            arr = np.array(rotated, dtype=np.uint8)
            arr[:, :, 0], arr[:, :, 1], arr[:, :, 2] = ink_rgb
            colored = Image.fromarray(arr, mode="RGBA")
            b_off = int(round(chosen.get("baseline_offset", 0) * sc))
            out.append((colored, b_off, nw + 1.5))
        return out

    patches = build_patches(target_h)
    total_w = sum(adv for _, _, adv in patches)
    effective_h = target_h
    if max_width is not None and total_w > max_width and total_w > 0:
        effective_h = max(11.0, target_h * (max_width / total_w))
        patches = build_patches(effective_h)
        total_w = sum(adv for _, _, adv in patches)

    cx, cy = center_xy
    x = cx - total_w / 2.0
    base_y = cy + effective_h * 0.42
    for colored, b_off, adv in patches:
        if colored is not None:
            canvas.alpha_composite(colored, (int(round(x)), int(round(base_y - colored.height + b_off))))
        x += adv


def generate_handdrawn_figure(
    kind: str,
    spec: str,
    glyph_bank: dict[str, list[dict]],
    ink_rgb: tuple[int, int, int] = (26, 58, 138),
    seed: int = 42,
) -> Image.Image:
    """
    Generate a transparent RGBA hand-drawn figure (flowchart, bar_chart, line_graph, triangle)
    with wobbly pen strokes, double-pass sketch effect, and cloned handwriting labels.
    """
    rng = random.Random(seed)
    w, h = 760, 420
    canvas = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    draw = ImageDraw.Draw(canvas)
    stroke = (ink_rgb[0], ink_rgb[1], ink_rgb[2], 235)

    if kind == "flowchart":
        steps = [s.strip() for s in spec.replace("->", "\n").splitlines() if s.strip()][:5]
        if not steps:
            steps = ["input", "process", "output"]
        n = len(steps)
        box_w = min(170, (w - 80 - (n - 1) * 44) // max(1, n))
        box_h = 84
        total_w = n * box_w + (n - 1) * 44
        start_x = (w - total_w) / 2.0
        cy = h / 2.0
        for idx, label in enumerate(steps):
            bx0 = start_x + idx * (box_w + 44)
            by0 = cy - box_h / 2.0
            _draw_wobbly_rect(draw, (bx0, by0, bx0 + box_w, by0 + box_h), stroke, 3, rng)
            _render_cloned_label(
                canvas, label[:14], (bx0 + box_w / 2.0, cy), glyph_bank, ink_rgb, 24.0, rng, max_width=box_w - 22
            )
            if idx < n - 1:
                _draw_wobbly_arrow(draw, (bx0 + box_w + 4, cy), (bx0 + box_w + 40, cy), stroke, 3, rng)

    elif kind == "bar_chart":
        pairs: list[tuple[str, float]] = []
        for token in spec.replace("\n", ",").split(","):
            if ":" in token:
                lbl, val = token.split(":", 1)
                try:
                    pairs.append((lbl.strip()[:8], float(val.strip())))
                except ValueError:
                    pass
        if not pairs:
            pairs = [("mon", 35), ("tue", 70), ("wed", 55), ("thu", 85)]
        pairs = pairs[:7]
        ox, oy = 90.0, h - 70.0
        ax_w, ax_h = w - 150.0, h - 130.0
        _draw_wobbly_arrow(draw, (ox, oy), (ox + ax_w, oy), stroke, 3, rng)
        _draw_wobbly_arrow(draw, (ox, oy), (ox, oy - ax_h), stroke, 3, rng)

        max_v = max(v for _, v in pairs) or 1.0
        slot_w = ax_w / (len(pairs) + 0.5)
        bar_w = slot_w * 0.58
        for idx, (lbl, val) in enumerate(pairs):
            bx0 = ox + (idx + 0.4) * slot_w
            bh = (val / max_v) * (ax_h - 30)
            _draw_wobbly_rect(draw, (bx0, oy - bh, bx0 + bar_w, oy), stroke, 3, rng)
            # Sketchy diagonal hatching inside bar
            for hy in range(int(oy - bh + 12), int(oy - 4), 14):
                draw_handwritten_line(draw, (bx0 + 4, hy), (bx0 + bar_w - 4, hy - 8), stroke, 2, 0.8, False, rng)
            _render_cloned_label(canvas, lbl, (bx0 + bar_w / 2.0, oy + 26), glyph_bank, ink_rgb, 20.0, rng)

    elif kind == "line_graph":
        vals: list[float] = []
        for tok in spec.replace("\n", ",").split(","):
            try:
                vals.append(float(tok.strip()))
            except ValueError:
                pass
        if len(vals) < 2:
            vals = [15, 38, 28, 62, 54, 88]
        ox, oy = 90.0, h - 70.0
        ax_w, ax_h = w - 150.0, h - 130.0
        _draw_wobbly_arrow(draw, (ox, oy), (ox + ax_w, oy), stroke, 3, rng)
        _draw_wobbly_arrow(draw, (ox, oy), (ox, oy - ax_h), stroke, 3, rng)

        min_v, max_v = min(vals), max(vals)
        span_v = (max_v - min_v) or 1.0
        pts = [
            (
                ox + 30 + (i / max(1, len(vals) - 1)) * (ax_w - 60),
                oy - 20 - ((v - min_v) / span_v) * (ax_h - 50),
            )
            for i, v in enumerate(vals)
        ]
        for i in range(len(pts) - 1):
            draw_handwritten_line(draw, pts[i], pts[i + 1], stroke, 3, 1.3, True, rng)
        for px, py in pts:
            draw.ellipse((px - 5, py - 5, px + 5, py + 5), fill=stroke)
        _render_cloned_label(canvas, "x", (ox + ax_w - 10, oy + 24), glyph_bank, ink_rgb, 22.0, rng)
        _render_cloned_label(canvas, "y", (ox - 28, oy - ax_h + 15), glyph_bank, ink_rgb, 22.0, rng)

    else:  # triangle / geometry
        labels = [s.strip() for s in spec.split(",") if s.strip()] or ["a", "b", "c"]
        p_top = (w / 2.0, 70.0)
        p_left = (w / 2.0 - 170.0, h - 80.0)
        p_right = (w / 2.0 + 170.0, h - 80.0)
        draw_handwritten_line(draw, p_top, p_right, stroke, 3, 1.2, True, rng)
        draw_handwritten_line(draw, p_right, p_left, stroke, 3, 1.2, True, rng)
        draw_handwritten_line(draw, p_left, p_top, stroke, 3, 1.2, True, rng)
        _render_cloned_label(canvas, labels[0][:10], (p_top[0], p_top[1] - 26), glyph_bank, ink_rgb, 24.0, rng)
        if len(labels) > 1:
            _render_cloned_label(canvas, labels[1][:10], (p_left[0] - 26, p_left[1] + 10), glyph_bank, ink_rgb, 24.0, rng)
        if len(labels) > 2:
            _render_cloned_label(canvas, labels[2][:10], (p_right[0] + 26, p_right[1] + 10), glyph_bank, ink_rgb, 24.0, rng)

    # Trim transparent margins
    bbox = canvas.getbbox()
    return canvas.crop(bbox) if bbox else canvas
