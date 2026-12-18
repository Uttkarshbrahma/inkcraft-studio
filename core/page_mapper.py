"""
Phase 2: Page Detection, Auto-Deskew, & Accurate Line Mapping.

Handles real phone photos of lined paper:
1. Optional 4-corner perspective warp (for angled full-page shots).
2. Automatic fine-angle deskew so ruled lines are dead-level horizontal.
3. Morphological horizontal-line isolation to ignore printed headers/logos.
4. Regularity-filtered line clustering & missing-line interpolation.
5. Vertical margin detection (choosing the inner line of double margins).
"""

from pathlib import Path
import cv2
import numpy as np


def create_demo_paper(output_path: Path, style: str = "college_ruled") -> Path:
    """
    Generate a realistic synthetic paper image for built-in presets:
    - 'college_ruled': blue horizontal lines + double pink vertical margin
    - 'plain': subtle textured off-white sheet
    - 'graph': light cyan engineering grid
    """
    width, height = 1000, 1300
    rng = np.random.default_rng(42)
    paper = np.full((height, width, 3), (244, 247, 250), dtype=np.uint8)
    noise = rng.integers(-5, 6, size=(height, width, 3), dtype=np.int16)
    paper = np.clip(paper.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    if style == "college_ruled":
        top_margin = 148
        line_spacing = 46
        for y in range(top_margin, height - 70, line_spacing):
            cv2.line(paper, (36, y), (width - 36, y), (218, 192, 170), 1, cv2.LINE_AA)
        margin_x = 132
        cv2.line(paper, (margin_x - 5, 36), (margin_x - 5, height - 36), (165, 165, 225), 1, cv2.LINE_AA)
        cv2.line(paper, (margin_x, 36), (margin_x, height - 36), (155, 155, 225), 2, cv2.LINE_AA)
    elif style == "graph":
        step = 32
        for x in range(48, width - 48, step):
            cv2.line(paper, (x, 48), (x, height - 48), (226, 222, 205), 1)
        for y in range(48, height - 48, step):
            cv2.line(paper, (48, y), (width - 48, y), (226, 222, 205), 1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), paper)
    return output_path


def _order_corners(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def detect_and_warp_page(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """Find the largest 4-corner page contour and perspective-warp it."""
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    min_area = 0.25 * w * h
    for cnt in contours[:5]:
        if cv2.contourArea(cnt) < min_area:
            break
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4:
            pts = _order_corners(approx.reshape(4, 2).astype(np.float32))
            max_w = int(max(np.linalg.norm(pts[2] - pts[3]), np.linalg.norm(pts[1] - pts[0])))
            max_h = int(max(np.linalg.norm(pts[1] - pts[2]), np.linalg.norm(pts[0] - pts[3])))
            if max_w < 100 or max_h < 100:
                continue
            dst = np.array(
                [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                dtype=np.float32,
            )
            matrix = cv2.getPerspectiveTransform(pts, dst)
            return cv2.warpPerspective(image, matrix, (max_w, max_h)), True

    return image, False


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate fine tilt angle (in degrees) of horizontal ruled lines."""
    h, w = gray.shape[:2]
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 25, 80)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 1800,  # 0.1 degree precision
        threshold=80,
        minLineLength=int(w * 0.30),
        maxLineGap=25,
    )
    if lines is None:
        return 0.0

    angles: list[float] = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        if x2 == x1:
            continue
        angle = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if -8.0 <= angle <= 8.0:
            angles.append(angle)

    if len(angles) < 3:
        return 0.0
    return float(np.median(angles))


def _deskew_image(image: np.ndarray) -> tuple[np.ndarray, float]:
    """Rotate image by the median ruled-line skew angle so lines are horizontal."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    angle = _estimate_skew_angle(gray)
    if abs(angle) < 0.15:
        return image, 0.0
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        image, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    return rotated, angle


def _cluster_positions(positions: list[int], tolerance: int = 10) -> list[int]:
    if not positions:
        return []
    sorted_pos = sorted(positions)
    clusters: list[list[int]] = [[sorted_pos[0]]]
    for p in sorted_pos[1:]:
        if p - clusters[-1][-1] <= tolerance:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [int(round(sum(c) / len(c))) for c in clusters]


def _filter_and_interpolate_lines(line_ys: list[int]) -> tuple[list[int], float]:
    """
    Remove double-detections (too close) and irregular header lines,
    then interpolate any missed lines.
    """
    if len(line_ys) < 2:
        return line_ys, 48.0

    # Estimate dominant spacing from all consecutive diffs
    diffs = np.diff(line_ys)
    # Ignore tiny diffs (< 12px) when estimating spacing
    meaningful = diffs[diffs >= 12]
    if len(meaningful) == 0:
        return line_ys, 48.0
    med_spacing = float(np.median(meaningful))

    # Merge lines that are closer than 55% of median spacing (keeps the lower/cleaner line)
    deduped = [line_ys[0]]
    for y in line_ys[1:]:
        if y - deduped[-1] < med_spacing * 0.55:
            # Replace with average if it's a double-edge of the same line
            deduped[-1] = int(round((deduped[-1] + y) / 2))
        else:
            deduped.append(y)

    # Recompute clean average spacing from valid gaps
    clean_diffs = np.diff(deduped)
    valid_diffs = clean_diffs[
        (clean_diffs >= med_spacing * 0.65) & (clean_diffs <= med_spacing * 1.35)
    ]
    avg_spacing = float(np.mean(valid_diffs)) if len(valid_diffs) > 0 else med_spacing

    # Interpolate any missing lines in the body
    filled = [deduped[0]]
    for y in deduped[1:]:
        gap = y - filled[-1]
        if gap > avg_spacing * 1.65:
            steps = int(round(gap / avg_spacing))
            step_size = gap / steps
            for s in range(1, steps):
                filled.append(int(round(filled[-1] + step_size)))
        filled.append(y)

    return filled, avg_spacing


def map_paper(
    image: np.ndarray,
    warp_page: bool = False,
    max_dim: int = 2000,
) -> dict:
    """
    Straighten, deskew, and detect horizontal ruled lines, spacing, and left margin.
    Downscales huge phone camera photos (>2000px) for fast mobile/desktop rendering.
    """
    h0, w0 = image.shape[:2]
    if max(h0, w0) > max_dim:
        scale = max_dim / float(max(h0, w0))
        image = cv2.resize(
            image, (int(round(w0 * scale)), int(round(h0 * scale))), interpolation=cv2.INTER_AREA
        )

    was_warped = False
    if warp_page:
        image, was_warped = detect_and_warp_page(image)

    # Auto-deskew so ruled lines are flat across the entire width
    image, skew_angle = _deskew_image(image)
    if abs(skew_angle) >= 0.15:
        was_warped = True

    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Normalize lighting/shadows
    bg = cv2.GaussianBlur(gray, (55, 55), 0)
    norm = cv2.divide(gray, bg, scale=255)

    # Adaptive threshold -> dark ink/lines become white (255)
    thresh = cv2.adaptiveThreshold(
        norm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 21, 8
    )

    # 1. Isolate ONLY long continuous horizontal lines (ignores text & logos!)
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 7), 1))
    horiz_mask = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, horiz_kernel)

    # Row projection: a true ruled line has >45% white pixels across the row
    row_strength = horiz_mask.sum(axis=1) / 255.0
    line_rows = np.where(row_strength >= w * 0.40)[0].tolist()
    raw_ys = _cluster_positions(line_rows, tolerance=6)

    # Filter & interpolate
    line_ys, avg_spacing = _filter_and_interpolate_lines(raw_ys)

    # Fallback if paper is completely unruled
    if not line_ys:
        top = int(h * 0.12)
        line_ys = list(range(top, h - int(h * 0.08), int(round(avg_spacing))))

    # 2. Isolate vertical margin lines in the left 35% of the page
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(60, h // 6)))
    vert_mask = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vert_kernel)
    left_zone = vert_mask[:, int(w * 0.03) : int(w * 0.35)]
    col_strength = left_zone.sum(axis=0) / 255.0
    margin_cols = (np.where(col_strength >= h * 0.35)[0] + int(w * 0.03)).tolist()
    margin_candidates = _cluster_positions(margin_cols, tolerance=6)

    # If there is a double-margin line (two lines ~10-30px apart), use the rightmost one + padding
    if margin_candidates:
        first_m = margin_candidates[0]
        nearby = [m for m in margin_candidates if m - first_m <= 35]
        left_margin_x = max(nearby) + max(18, int(w * 0.018))
    else:
        left_margin_x = int(w * 0.12)

    annotated = image.copy()
    for idx, y in enumerate(line_ys):
        cv2.line(annotated, (0, y), (w - 1, y), (0, 200, 0), 2)
        cv2.putText(
            annotated,
            f"L{idx + 1}",
            (left_margin_x + 8, max(20, y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 140, 0),
            1,
            cv2.LINE_AA,
        )
    cv2.line(annotated, (left_margin_x, 0), (left_margin_x, h - 1), (0, 0, 255), 2)

    return {
        "image": image,
        "was_warped": was_warped,
        "line_ys": line_ys,
        "avg_spacing": float(avg_spacing),
        "left_margin_x": int(left_margin_x),
        "margin_detected": bool(margin_candidates),
        "annotated": annotated,
    }
