"""
Phase 3: Text Rendering & Realism Engine (Multi-Page).

Composes words from extracted glyph variations, applies natural human jitter
(scale, rotation, baseline drift, kerning), recolors ink, and composites onto
the target paper using Multiply blending. Automatically clones the blank page
when text exceeds the available lines on the current page.
"""

import math
from pathlib import Path
import random
import re
import numpy as np
from PIL import Image


def _is_heading_line(line: str, next_line: str | None) -> tuple[bool, str]:
    """
    Detect whether a line is a heading and return (is_heading, cleaned_text).
    Matches Markdown (# ...), colon-terminated titles, numbered section titles,
    ALL-CAPS lines, and short title lines followed by longer body text.
    """
    stripped = line.strip()
    if not stripped or stripped == "[DIAGRAM]":
        return False, line

    # Markdown heading (#, ##, ###)
    md_match = re.match(r"^#{1,6}\s+(.+)$", stripped)
    if md_match:
        return True, md_match.group(1).strip()

    # Ignore normal sentences ending with sentence punctuation (other than ':')
    words = stripped.split()
    if len(stripped) > 65 or len(words) > 9:
        return False, line

    if stripped.endswith(":"):
        return True, stripped

    if stripped.isupper() and any(c.isalpha() for c in stripped):
        return True, stripped

    if stripped[-1] in ".!?,;":
        return False, line

    # Short line without trailing punctuation followed by a non-empty body line
    if next_line is not None and next_line.strip():
        return True, stripped

    return False, line


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    if len(cleaned) != 6:
        return (24, 48, 128)
    return tuple(int(cleaned[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _load_glyph_bank(glyphs_dir: Path, glyph_records: list[dict]) -> dict[str, list[dict]]:
    """Load all extracted glyph RGBA images grouped by character."""
    bank: dict[str, list[dict]] = {}
    for rec in glyph_records:
        img_path = glyphs_dir / rec["filename"]
        if not img_path.exists():
            continue
        pil_glyph = Image.open(img_path).convert("RGBA")
        bank.setdefault(rec["character"], []).append(
            {
                "image": pil_glyph,
                "baseline_offset": rec.get("baseline_offset", 0),
                "variation_idx": rec.get("variation_idx", 0),
            }
        )
    return bank


def _recolor_glyph(
    glyph: Image.Image,
    ink_rgb: tuple[int, int, int],
    rng: random.Random,
    ink_opacity: float = 1.0,
) -> Image.Image:
    """Recolor glyph RGB channels to ink_rgb with slight natural ink density variation."""
    arr = np.array(glyph, dtype=np.uint8)
    r, g, b = ink_rgb
    arr[:, :, 0] = r
    arr[:, :, 1] = g
    arr[:, :, 2] = b
    pressure = rng.uniform(0.88, 1.0) * max(0.35, min(1.0, ink_opacity))
    arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * pressure, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _multiply_blend_arr(paper_arr: np.ndarray, ink_rgba: Image.Image) -> Image.Image:
    """
    Blend transparent ink layer onto a pre-converted float32 paper array using Multiply mode:
    result = paper * (1 - alpha) + (paper * ink / 255) * alpha
    """
    ink_arr = np.asarray(ink_rgba, dtype=np.float32)

    alpha = ink_arr[:, :, 3:4] / 255.0
    ink_rgb = ink_arr[:, :, :3]
    multiplied = (paper_arr * ink_rgb) / 255.0
    blended = paper_arr * (1.0 - alpha) + multiplied * alpha

    return Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), mode="RGB")


def _apply_scan_shadow(page: Image.Image) -> Image.Image:
    """Apply subtle natural lighting falloff and soft edge vignette like a real scan/photo."""
    arr = np.array(page, dtype=np.float32)
    h, w = arr.shape[:2]
    y_grad = np.linspace(0.98, 0.94, h, dtype=np.float32)[:, None]
    x_grad = np.linspace(0.96, 1.0, w, dtype=np.float32)[None, :]
    vignette = (y_grad * x_grad)[:, :, None]
    return Image.fromarray(np.clip(arr * vignette, 0, 255).astype(np.uint8), mode="RGB")


def render_handwriting_multipage(
    paper_bgr: np.ndarray,
    line_ys: list[int],
    avg_spacing: float,
    left_margin_x: int,
    text: str,
    glyphs_dir: Path,
    glyph_records: list[dict],
    ink_color: str = "#1A3A8A",
    jitter: float = 0.5,
    letter_scale: float = 1.0,
    word_spacing: float = 1.0,
    letter_spacing: float = 1.0,
    slant_deg: float = 0.0,
    baseline_shift: int = 0,
    ink_opacity: float = 1.0,
    margin_offset: int = 0,
    skip_top_lines: int = 0,
    scan_shadow: bool = False,
    show_page_numbers: bool = False,
    format_headings: bool = True,
    diagram_img: Image.Image | None = None,
    diagram_lines_span: int = 6,
    diagram_align: str = "center",
    preloaded_bank: dict[str, list[dict]] | None = None,
    seed: int | None = None,
) -> tuple[list[Image.Image], dict]:
    """
    Render text word-by-word onto paper_bgr along detected lines.
    Automatically clones the blank page when text reaches the end of a page.
    Returns (list_of_pil_rgb_pages, stats_dict).
    """
    rng = random.Random(seed)
    paper_rgb = Image.fromarray(paper_bgr[:, :, ::-1], mode="RGB")
    w, h = paper_rgb.size
    right_margin_x = w - int(max(36, w * 0.04))

    bank = preloaded_bank if preloaded_bank is not None else _load_glyph_bank(glyphs_dir, glyph_records)
    ink_rgb = _hex_to_rgb(ink_color)

    # Target x-height ~52% of line spacing; use median height of normal letters as reference
    ref_chars = [ch for ch in "acemnorsuvwxz" if ch in bank]
    ref_heights = [g["image"].height for ch in ref_chars for g in bank[ch]]
    if not ref_heights:
        ref_heights = [g["image"].height for glyphs in bank.values() for g in glyphs]
    ref_h = float(np.median(ref_heights)) if ref_heights else 40.0

    active_lines = line_ys[skip_top_lines:] if 0 < skip_top_lines < len(line_ys) else line_ys

    target_x_h = max(14.0, avg_spacing * 0.52 * letter_scale)
    base_scale = target_x_h / max(1.0, ref_h)
    space_width = target_x_h * 0.72 * max(0.4, word_spacing)

    effective_left_x = max(20, left_margin_x + margin_offset)
    pages_ink: list[Image.Image] = [Image.new("RGBA", (w, h), (255, 255, 255, 0))]
    line_idx = 0
    cursor_x = float(effective_left_x)
    last_var: dict[str, int] = {}
    chars_rendered = 0
    total_lines_used = 1

    def new_line() -> None:
        nonlocal line_idx, cursor_x, total_lines_used
        line_idx += 1
        if line_idx >= len(active_lines):
            # Page ended -> clone a fresh blank page and continue from line 1
            pages_ink.append(Image.new("RGBA", (w, h), (255, 255, 255, 0)))
            line_idx = 0
        cursor_x = float(effective_left_x + rng.uniform(-2.5, 3.5) * jitter)
        total_lines_used += 1

    def prepare_word(word: str) -> list[tuple[Image.Image | None, int, int, float]]:
        """Pre-render each character in a word so we know its exact pixel width before placing."""
        items: list[tuple[Image.Image | None, int, int, float]] = []
        for ch in word:
            lookup = ch if ch in bank else ch.lower()
            if lookup not in bank:
                items.append((None, 0, 0, space_width * 0.55))
                continue

            choices = bank[lookup]
            if len(choices) > 1 and last_var.get(lookup) is not None:
                filtered = [c for c in choices if c["variation_idx"] != last_var[lookup]]
                chosen = rng.choice(filtered or choices)
            else:
                chosen = rng.choice(choices)
            last_var[lookup] = chosen["variation_idx"]

            glyph_img: Image.Image = chosen["image"]
            orig_w, orig_h = glyph_img.size

            scale = base_scale * rng.uniform(1.0 - 0.05 * jitter, 1.0 + 0.05 * jitter)
            new_w = max(2, int(round(orig_w * scale)))
            new_h = max(2, int(round(orig_h * scale)))
            resized = glyph_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

            angle = slant_deg + rng.uniform(-2.8 * jitter, 2.8 * jitter)
            rotated = resized.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
            colored = _recolor_glyph(rotated, ink_rgb, rng, ink_opacity=ink_opacity)

            b_offset = int(round(chosen["baseline_offset"] * scale))
            y_drift = int(round(rng.uniform(-1.8 * jitter, 1.8 * jitter))) + baseline_shift
            kerning = (rng.uniform(0.8, 2.8) * jitter + 2.0) * letter_spacing - 2.0
            items.append((colored, b_offset, y_drift, max(1.0, new_w + kerning)))
        return items

    def place_diagram(diag: Image.Image) -> None:
        nonlocal line_idx, cursor_x, total_lines_used
        span = max(2, min(len(active_lines), diagram_lines_span))
        # Move to next line if we're mid-line
        if cursor_x > effective_left_x + 8:
            new_line()
        # If not enough lines left on current page, clone a new page
        if line_idx + span > len(active_lines):
            pages_ink.append(Image.new("RGBA", (w, h), (255, 255, 255, 0)))
            line_idx = 0
            total_lines_used += 1

        target_diag_h = int(round(avg_spacing * span * 0.92))
        max_diag_w = max(80, right_margin_x - effective_left_x)
        scale_d = min(target_diag_h / max(1, diag.height), max_diag_w / max(1, diag.width))
        dw = max(10, int(round(diag.width * scale_d)))
        dh = max(10, int(round(diag.height * scale_d)))
        resized_d = diag.convert("RGBA").resize((dw, dh), Image.Resampling.LANCZOS)

        # Re-tint diagram RGB to match exact pen ink_rgb & ink_opacity
        d_arr = np.array(resized_d, dtype=np.uint8)
        d_arr[:, :, 0] = ink_rgb[0]
        d_arr[:, :, 1] = ink_rgb[1]
        d_arr[:, :, 2] = ink_rgb[2]
        d_arr[:, :, 3] = np.clip(
            d_arr[:, :, 3].astype(np.float32) * max(0.35, min(1.0, ink_opacity)), 0, 255
        ).astype(np.uint8)
        tinted = Image.fromarray(d_arr, mode="RGBA")

        if diagram_align == "left":
            dx = effective_left_x
        else:
            dx = effective_left_x + max(0, (max_diag_w - dw) // 2)

        top_y = active_lines[line_idx] - int(round(avg_spacing * 0.7))
        dy = max(8, top_y)
        pages_ink[-1].alpha_composite(tinted, (dx, dy))

        # Advance only by the actual ruled lines occupied by the placed diagram height
        actual_span = max(2, int(math.ceil((dh + avg_spacing * 0.5) / max(1.0, avg_spacing))))
        line_idx += actual_span
        total_lines_used += actual_span
        if line_idx >= len(active_lines):
            pages_ink.append(Image.new("RGBA", (w, h), (255, 255, 255, 0)))
            line_idx = 0
        cursor_x = float(effective_left_x)

    diagram_placed = False
    paragraphs = text.splitlines()
    p_idx = 0
    while p_idx < len(paragraphs):
        paragraph = paragraphs[p_idx]
        if diagram_img is not None and paragraph.strip() == "[DIAGRAM]":
            place_diagram(diagram_img)
            diagram_placed = True
            p_idx += 1
            continue

        if p_idx > 0:
            new_line()

        next_p = paragraphs[p_idx + 1] if p_idx + 1 < len(paragraphs) else None
        is_heading = False
        render_para = paragraph
        if format_headings:
            is_heading, cleaned_h = _is_heading_line(paragraph, next_p)
            if is_heading:
                render_para = cleaned_h.upper()

        words = render_para.split(" ")
        for w_idx, word in enumerate(words):
            if not word:
                cursor_x += space_width
                continue

            if diagram_img is not None and word == "[DIAGRAM]":
                place_diagram(diagram_img)
                diagram_placed = True
                continue

            rendered_chars = prepare_word(word)
            word_width = sum(adv for _, _, _, adv in rendered_chars)

            # Wrap to next line (or next cloned page) if word won't fit
            if cursor_x > effective_left_x + 8 and cursor_x + word_width > right_margin_x:
                new_line()

            base_y = active_lines[line_idx]
            ink_layer = pages_ink[-1]

            for colored, b_offset, y_drift, advance in rendered_chars:
                if colored is not None:
                    paste_x = int(round(cursor_x))
                    paste_y = int(round(base_y - colored.height + b_offset + y_drift))
                    ink_layer.alpha_composite(colored, (paste_x, paste_y))
                    chars_rendered += 1
                cursor_x += advance

            if w_idx < len(words) - 1:
                cursor_x += space_width * rng.uniform(0.85, 1.15)

        # Leave one blank ruled line after every heading
        if is_heading and next_p is not None:
            new_line()
            # If the user already had an empty line right after the heading, skip it
            # so we leave exactly 1 blank line instead of 2
            if not next_p.strip():
                p_idx += 1

        p_idx += 1

    if diagram_img is not None and not diagram_placed:
        place_diagram(diagram_img)

    if show_page_numbers:
        for p_num, ink_layer in enumerate(pages_ink, start=1):
            num_items = prepare_word(str(p_num))
            num_w = sum(adv for _, _, _, adv in num_items)
            nx = float(w - max(56, w * 0.07) - num_w)
            ny = active_lines[-1] + int(round(avg_spacing * 0.75))
            if ny < h - 12:
                for colored, b_offset, y_drift, advance in num_items:
                    if colored is not None:
                        ink_layer.alpha_composite(
                            colored,
                            (int(round(nx)), int(round(ny - colored.height + b_offset + y_drift))),
                        )
                    nx += advance

    paper_arr = np.asarray(paper_rgb, dtype=np.float32)
    final_pages = [_multiply_blend_arr(paper_arr, ink_layer) for ink_layer in pages_ink]
    if scan_shadow:
        final_pages = [_apply_scan_shadow(p) for p in final_pages]

    return final_pages, {
        "chars_rendered": chars_rendered,
        "lines_used": total_lines_used,
        "total_lines_available": len(active_lines),
        "page_count": len(final_pages),
    }


def render_handwriting(
    paper_bgr: np.ndarray,
    line_ys: list[int],
    avg_spacing: float,
    left_margin_x: int,
    text: str,
    glyphs_dir: Path,
    glyph_records: list[dict],
    ink_color: str = "#1A3A8A",
    jitter: float = 0.5,
    letter_scale: float = 1.0,
    seed: int | None = None,
) -> tuple[Image.Image, dict]:
    """Single-page wrapper around render_handwriting_multipage."""
    pages, stats = render_handwriting_multipage(
        paper_bgr,
        line_ys,
        avg_spacing,
        left_margin_x,
        text,
        glyphs_dir,
        glyph_records,
        ink_color,
        jitter,
        letter_scale,
        seed,
    )
    return pages[0], stats
