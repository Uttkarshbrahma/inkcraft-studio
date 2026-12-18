"""
Maximized Freeform Handwriting Sample Scanner & Style DNA Cloner.

Segments a handwritten photo into lines -> words -> characters:
1. Auto-deskew, shadow normalization, and morphological ruled-line removal.
2. Line & word grouping using gap statistics.
3. Word-level alignment against the transcript:
   - Splits touching/cursive characters at vertical ink-projection valleys.
   - Merges broken strokes/dots when a word has extra fragments.
4. Extracts transparent RGBA PNGs (up to 5 variations per character).
5. Measures real Style DNA (slant angle, letter spacing, word spacing, jitter).
"""

from pathlib import Path
import cv2
import numpy as np

from core.grid_extractor import save_metadata_json
from core.io_utils import load_input_image


DEFAULT_SAMPLE_PROMPT = (
    "the quick brown fox jumps over the lazy dog 0123456789 ! ? , . -"
)


def _estimate_skew(gray: np.ndarray) -> float:
    h, w = gray.shape[:2]
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 30, 90)
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 1800, threshold=70, minLineLength=int(w * 0.25), maxLineGap=25
    )
    if lines is None:
        return 0.0
    angles = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        if x2 == x1:
            continue
        ang = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if -8.0 <= ang <= 8.0:
            angles.append(ang)
    return float(np.median(angles)) if len(angles) >= 2 else 0.0


def _clean_ink_mask(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Deskew image, normalize lighting, remove ruled lines, return (deskewed_bgr, ink_mask)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ang = _estimate_skew(gray)
    if abs(ang) >= 0.15:
        h, w = image.shape[:2]
        mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), ang, 1.0)
        image = cv2.warpAffine(
            image, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    h, w = gray.shape[:2]
    bg = cv2.GaussianBlur(gray, (55, 55), 0)
    norm = cv2.divide(gray, bg, scale=255)

    thresh = cv2.adaptiveThreshold(
        norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 13
    )

    horiz_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 8), 1))
    horiz_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, horiz_k)
    vert_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 8)))
    vert_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vert_k)

    cleaned = cv2.subtract(thresh, cv2.dilate(horiz_lines, np.ones((3, 3), np.uint8)))
    cleaned = cv2.subtract(cleaned, cv2.dilate(vert_lines, np.ones((3, 3), np.uint8)))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return image, cleaned


def _group_into_lines(boxes: list[tuple[int, int, int, int]]) -> list[list[tuple[int, int, int, int]]]:
    """Group bounding boxes (x, y, w, h) into text lines top-to-bottom and merge vertical parts."""
    if not boxes:
        return []
    heights = [b[3] for b in boxes]
    med_h = float(np.median(heights)) if heights else 20.0
    line_tol = max(12.0, med_h * 0.65)

    sorted_by_y = sorted(boxes, key=lambda b: b[1] + b[3] / 2.0)
    lines: list[list[tuple[int, int, int, int]]] = [[sorted_by_y[0]]]
    line_centers = [sorted_by_y[0][1] + sorted_by_y[0][3] / 2.0]

    for b in sorted_by_y[1:]:
        cy = b[1] + b[3] / 2.0
        if abs(cy - line_centers[-1]) <= line_tol:
            lines[-1].append(b)
            line_centers[-1] = float(np.mean([x[1] + x[3] / 2.0 for x in lines[-1]]))
        else:
            lines.append([b])
            line_centers.append(cy)

    merged_lines: list[list[tuple[int, int, int, int]]] = []
    for line in lines:
        line.sort(key=lambda b: b[0])
        merged: list[tuple[int, int, int, int]] = []
        for x, y, bw, bh in line:
            if not merged:
                merged.append((x, y, bw, bh))
                continue
            px, py, pw, ph = merged[-1]
            overlap_x = min(px + pw, x + bw) - max(px, x)
            if overlap_x > -max(2, min(pw, bw) * 0.15) and (
                overlap_x >= min(pw, bw) * 0.35
                or (bh < med_h * 0.45 and abs((x + bw / 2) - (px + pw / 2)) < pw * 0.8)
            ):
                nx = min(px, x)
                ny = min(py, y)
                nx2 = max(px + pw, x + bw)
                ny2 = max(py + ph, y + bh)
                merged[-1] = (nx, ny, nx2 - nx, ny2 - ny)
            else:
                merged.append((x, y, bw, bh))
        merged_lines.append(merged)

    return merged_lines


def _split_line_into_words(
    line_boxes: list[tuple[int, int, int, int]], med_h: float
) -> tuple[list[list[tuple[int, int, int, int]]], list[float], list[float]]:
    """Split a line of character boxes into words using horizontal gap thresholding."""
    if not line_boxes:
        return [], [], []
    gaps = [
        max(0, line_boxes[i + 1][0] - (line_boxes[i][0] + line_boxes[i][2]))
        for i in range(len(line_boxes) - 1)
    ]
    word_gap_thresh = max(8.0, med_h * 0.38)
    words: list[list[tuple[int, int, int, int]]] = [[line_boxes[0]]]
    intra_gaps: list[float] = []
    inter_gaps: list[float] = []

    for i, gap in enumerate(gaps):
        if gap >= word_gap_thresh:
            words.append([line_boxes[i + 1]])
            inter_gaps.append(float(gap))
        else:
            words[-1].append(line_boxes[i + 1])
            intra_gaps.append(float(gap))

    return words, intra_gaps, inter_gaps


def _split_widest_box(
    boxes: list[tuple[int, int, int, int]], mask: np.ndarray
) -> list[tuple[int, int, int, int]]:
    """Split the widest box at its minimum vertical ink projection valley."""
    if not boxes:
        return boxes
    idx = max(range(len(boxes)), key=lambda i: boxes[i][2])
    x, y, bw, bh = boxes[idx]
    if bw < 10:
        return boxes

    sub_mask = mask[y : y + bh, x : x + bw]
    col_sum = sub_mask.sum(axis=0)
    # Search in middle 50% of the blob for the thinnest ink column
    lo = max(2, int(bw * 0.25))
    hi = min(bw - 2, int(bw * 0.75))
    if hi <= lo:
        split_rel = bw // 2
    else:
        split_rel = lo + int(np.argmin(col_sum[lo:hi]))

    left = (x, y, split_rel, bh)
    right = (x + split_rel, y, bw - split_rel, bh)
    return boxes[:idx] + [left, right] + boxes[idx + 1 :]


def _merge_closest_boxes(boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """Merge the two horizontally closest adjacent boxes."""
    if len(boxes) < 2:
        return boxes
    best_i = min(
        range(len(boxes) - 1),
        key=lambda i: boxes[i + 1][0] - (boxes[i][0] + boxes[i][2]),
    )
    x1, y1, w1, h1 = boxes[best_i]
    x2, y2, w2, h2 = boxes[best_i + 1]
    nx, ny = min(x1, x2), min(y1, y2)
    nx2, ny2 = max(x1 + w1, x2 + w2), max(y1 + h1, y2 + h2)
    return boxes[:best_i] + [(nx, ny, nx2 - nx, ny2 - ny)] + boxes[best_i + 2 :]


def _measure_slant_deg(mask_crop: np.ndarray) -> float:
    """Estimate character slant angle in degrees using central image moments."""
    m = cv2.moments(mask_crop, binaryImage=True)
    if abs(m["mu02"]) < 1e-3:
        return 0.0
    skew = m["mu11"] / m["mu02"]
    ang = float(np.degrees(np.arctan(skew)))
    return float(np.clip(ang, -12.0, 12.0))


def scan_handwriting_sample(
    image_path: Path,
    transcript: str,
    output_dir: Path,
    existing_var_counts: dict[str, int] | None = None,
    max_variations: int = 5,
) -> tuple[list[dict], dict]:
    """
    Scan a freeform handwriting sample (photo or 300-DPI PDF) using word-level alignment,
    save transparent RGBA PNGs + metadata.json, and return (extracted_glyphs, style_dna).
    """
    image = load_input_image(image_path)

    deskewed, mask = _clean_ink_mask(image)
    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)

    raw_boxes: list[tuple[int, int, int, int]] = []
    for i in range(1, num_labels):
        x, y, bw, bh, area = stats[i]
        if area < 12 or bw < 3 or bh < 4:
            continue
        raw_boxes.append((int(x), int(y), int(bw), int(bh)))

    if not raw_boxes:
        raise ValueError("No handwriting ink detected in the sample photo.")

    lines = _group_into_lines(raw_boxes)
    med_h = float(np.median([b[3] for b in raw_boxes]))

    detected_words: list[list[tuple[int, int, int, int]]] = []
    all_intra_gaps: list[float] = []
    all_inter_gaps: list[float] = []
    for line in lines:
        words, intra, inter = _split_line_into_words(line, med_h)
        detected_words.extend(words)
        all_intra_gaps.extend(intra)
        all_inter_gaps.extend(inter)

    transcript_words = [w for w in transcript.split() if w]
    if not transcript_words:
        raise ValueError("Transcript cannot be empty.")

    # Align word-by-word when word counts are close; otherwise fall back to flat alignment
    aligned_pairs: list[tuple[str, tuple[int, int, int, int]]] = []
    if len(detected_words) == len(transcript_words):
        for t_word, w_boxes in zip(transcript_words, detected_words):
            adj = list(w_boxes)
            while len(adj) < len(t_word):
                next_adj = _split_widest_box(adj, mask)
                if len(next_adj) == len(adj):
                    break
                adj = next_adj
            while len(adj) > len(t_word):
                adj = _merge_closest_boxes(adj)
            for ch, box in zip(t_word, adj):
                aligned_pairs.append((ch, box))
    else:
        ordered_boxes = [box for line in lines for box in line]
        target_chars = [ch for ch in transcript if not ch.isspace()]
        for ch, box in zip(target_chars, ordered_boxes):
            aligned_pairs.append((ch, box))

    output_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[dict] = []
    var_counts = dict(existing_var_counts or {})
    descenders = set("gjpqy,")

    heights: list[int] = []
    slants: list[float] = []

    for ch, (x, y, bw, bh) in aligned_pairs:
        heights.append(bh)
        pad = 2
        x0 = max(0, x - pad)
        y0 = max(0, y - pad)
        x1 = min(deskewed.shape[1], x + bw + pad)
        y1 = min(deskewed.shape[0], y + bh + pad)

        crop_bgr = deskewed[y0:y1, x0:x1]
        crop_alpha = mask[y0:y1, x0:x1]
        slants.append(_measure_slant_deg(crop_alpha))

        v_idx = var_counts.get(ch, 0)
        if v_idx >= max_variations:
            continue
        var_counts[ch] = v_idx + 1

        rgba = np.zeros((crop_alpha.shape[0], crop_alpha.shape[1], 4), dtype=np.uint8)
        rgba[:, :, :3] = crop_bgr
        rgba[:, :, 3] = crop_alpha

        safe_name = f"ord_{ord(ch)}_v{v_idx}.png"
        cv2.imwrite(str(output_dir / safe_name), rgba)

        baseline_offset = int(round(rgba.shape[0] * 0.35)) if ch in descenders else 0
        extracted.append(
            {
                "character": ch,
                "variation_idx": v_idx,
                "filename": safe_name,
                "width": int(rgba.shape[1]),
                "height": int(rgba.shape[0]),
                "baseline_offset": baseline_offset,
            }
        )

    avg_h = float(np.mean(heights)) if heights else 32.0
    avg_slant = round(float(np.median(slants)), 1) if slants else 0.0
    avg_intra = float(np.median(all_intra_gaps)) if all_intra_gaps else avg_h * 0.12
    avg_inter = float(np.median(all_inter_gaps)) if all_inter_gaps else avg_h * 0.55

    style_dna = {
        "detected_blobs": sum(len(l) for l in lines),
        "detected_words": len(detected_words),
        "transcript_words": len(transcript_words),
        "matched_glyphs": len(extracted),
        "unique_chars": len(var_counts),
        "avg_char_height_px": round(avg_h, 1),
        "lines_found": len(lines),
        "slant_deg": avg_slant,
        "recommended_letter_spacing": round(float(np.clip(0.85 + avg_intra / max(1.0, avg_h), 0.7, 1.5)), 2),
        "recommended_word_spacing": round(float(np.clip(0.75 + avg_inter / max(1.0, avg_h), 0.7, 1.6)), 2),
    }
    save_metadata_json(output_dir, extracted)
    return extracted, style_dna
