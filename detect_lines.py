"""
Phase 2 Starter: Blank Paper Page Detection & Horizontal Line Mapping.

Detects horizontal ruled lines, average line spacing, and left margin
on a photo of blank lined paper using OpenCV and Hough Line Transform.

Usage:
    python detect_lines.py path/to/paper.jpg
    python detect_lines.py --demo
"""

import argparse
from pathlib import Path
import cv2
import numpy as np


def create_demo_paper(output_path: Path) -> Path:
    """Generate a realistic synthetic lined-paper image for testing."""
    width, height = 1000, 1300
    # Slightly off-white paper background with subtle grain
    rng = np.random.default_rng(42)
    paper = np.full((height, width, 3), (242, 245, 248), dtype=np.uint8)
    noise = rng.integers(-6, 7, size=(height, width, 3), dtype=np.int16)
    paper = np.clip(paper.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    # Top header space + horizontal ruled lines
    top_margin = 160
    line_spacing = 48
    for y in range(top_margin, height - 80, line_spacing):
        cv2.line(paper, (40, y), (width - 40, y), (210, 185, 165), 1, cv2.LINE_AA)

    # Vertical left margin line (reddish/pink)
    margin_x = 140
    cv2.line(paper, (margin_x, 40), (margin_x, height - 40), (150, 150, 220), 2, cv2.LINE_AA)

    cv2.imwrite(str(output_path), paper)
    return output_path


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner points as: top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def detect_and_warp_page(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """
    Attempt to find the largest 4-corner page contour and perspective-warp it
    into a top-down rectangle. Returns (warped_or_original, was_warped).
    """
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    min_area = 0.25 * w * h
    for cnt in contours[:5]:
        area = cv2.contourArea(cnt)
        if area < min_area:
            break
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4:
            pts = order_corners(approx.reshape(4, 2).astype(np.float32))
            width_a = np.linalg.norm(pts[2] - pts[3])
            width_b = np.linalg.norm(pts[1] - pts[0])
            max_w = int(max(width_a, width_b))

            height_a = np.linalg.norm(pts[1] - pts[2])
            height_b = np.linalg.norm(pts[0] - pts[3])
            max_h = int(max(height_a, height_b))

            if max_w < 100 or max_h < 100:
                continue

            dst = np.array(
                [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                dtype=np.float32,
            )
            matrix = cv2.getPerspectiveTransform(pts, dst)
            warped = cv2.warpPerspective(image, matrix, (max_w, max_h))
            return warped, True

    return image, False


def cluster_positions(positions: list[int], tolerance: int = 12) -> list[int]:
    """Merge nearby 1D coordinates into single averaged line positions."""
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


def detect_lines_and_margin(
    image: np.ndarray,
    angle_tol_deg: float = 3.0,
) -> dict:
    """
    Detect horizontal ruled lines, average spacing, and left margin.
    Returns a dict with keys: line_ys, avg_spacing, left_margin_x, annotated.
    """
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Enhance subtle ruled lines using adaptive thresholding + Canny
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(blurred, 20, 70, apertureSize=3)

    min_horiz_len = int(w * 0.25)
    raw_lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=80,
        minLineLength=min_horiz_len,
        maxLineGap=25,
    )

    horiz_ys: list[int] = []
    vert_xs: list[int] = []

    if raw_lines is not None:
        for line in raw_lines.reshape(-1, 4):
            x1, y1, x2, y2 = line
            dx = x2 - x1
            dy = y2 - y1
            length = np.hypot(dx, dy)
            if length < 1:
                continue
            angle = abs(np.degrees(np.arctan2(dy, dx)))

            # Near-horizontal lines
            if angle <= angle_tol_deg or abs(angle - 180.0) <= angle_tol_deg:
                horiz_ys.append(int(round((y1 + y2) / 2)))

            # Near-vertical lines in the left 35% of the page (margin candidates)
            elif abs(angle - 90.0) <= angle_tol_deg and length >= h * 0.25:
                mid_x = int(round((x1 + x2) / 2))
                if int(w * 0.03) <= mid_x <= int(w * 0.35):
                    vert_xs.append(mid_x)

    line_ys = cluster_positions(horiz_ys, tolerance=12)
    spacings = np.diff(line_ys) if len(line_ys) >= 2 else np.array([])
    # Filter outlier spacings (e.g. header gap) using median-based filtering
    if len(spacings) > 0:
        med = float(np.median(spacings))
        valid_spacings = spacings[(spacings >= med * 0.6) & (spacings <= med * 1.4)]
        avg_spacing = float(np.mean(valid_spacings)) if len(valid_spacings) > 0 else med
    else:
        avg_spacing = 0.0

    margin_candidates = cluster_positions(vert_xs, tolerance=15)
    left_margin_x = margin_candidates[0] if margin_candidates else int(w * 0.12)

    # Draw annotated visualization
    annotated = image.copy()
    for idx, y in enumerate(line_ys):
        cv2.line(annotated, (0, y), (w - 1, y), (0, 200, 0), 2)
        cv2.putText(
            annotated,
            f"L{idx + 1} (y={y})",
            (left_margin_x + 8, max(20, y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 140, 0),
            1,
            cv2.LINE_AA,
        )

    cv2.line(annotated, (left_margin_x, 0), (left_margin_x, h - 1), (0, 0, 255), 2)
    cv2.putText(
        annotated,
        f"Margin (x={left_margin_x})",
        (left_margin_x + 8, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (0, 0, 220),
        2,
        cv2.LINE_AA,
    )

    return {
        "line_ys": line_ys,
        "avg_spacing": avg_spacing,
        "left_margin_x": left_margin_x,
        "margin_detected": bool(margin_candidates),
        "annotated": annotated,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Detect horizontal lines, spacing, and left margin on blank paper."
    )
    parser.add_argument(
        "image",
        nargs="?",
        help="Path to the input paper photo. Omit or use --demo to generate a test image.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Generate a synthetic lined-paper image and run detection on it.",
    )
    parser.add_argument(
        "--warp",
        action="store_true",
        help="Attempt automatic 4-corner page detection and perspective straightening.",
    )
    parser.add_argument(
        "--output",
        default="output_lines.png",
        help="Path to save the annotated output image (default: output_lines.png).",
    )
    args = parser.parse_args()

    if args.demo or args.image is None:
        demo_path = Path("demo_paper.png")
        create_demo_paper(demo_path)
        image_path = demo_path
        print(f"Generated synthetic test image: {demo_path}")
    else:
        image_path = Path(args.image)
        if not image_path.exists():
            raise FileNotFoundError(f"Input image not found: {image_path}")

    image = cv2.imread(str(image_path))
    if image is None:
        raise ValueError(f"Could not decode image: {image_path}")

    was_warped = False
    if args.warp:
        image, was_warped = detect_and_warp_page(image)

    result = detect_lines_and_margin(image)
    cv2.imwrite(args.output, result["annotated"])

    print(f"Page warped:        {was_warped}")
    print(f"Lines detected:     {len(result['line_ys'])}")
    print(f"Average spacing:    {result['avg_spacing']:.1f} px")
    margin_src = "detected" if result["margin_detected"] else "fallback (12% width)"
    print(f"Left margin:        x={result['left_margin_x']} px ({margin_src})")
    print(f"Line Y-coordinates: {result['line_ys']}")
    print(f"Saved visualization: {args.output}")


if __name__ == "__main__":
    main()
