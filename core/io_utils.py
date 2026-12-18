"""
Shared input loader supporting both image photos (PNG/JPG) and scanned PDFs (300 DPI via PyMuPDF).
"""

from pathlib import Path
import cv2
import numpy as np


def load_input_image(file_path: Path) -> np.ndarray:
    """
    Load an image from a photo file or rasterize page 1 of a PDF at 300 DPI.
    Returns a BGR numpy array suitable for OpenCV.
    """
    path_str = str(file_path)
    if path_str.lower().endswith(".pdf"):
        import fitz  # PyMuPDF

        doc = fitz.open(path_str)
        if len(doc) == 0:
            raise ValueError("Uploaded PDF has no pages.")
        page = doc.load_page(0)
        pix = page.get_pixmap(dpi=300)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
        if pix.n == 4:
            return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
        if pix.n == 1:
            return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)

    image = cv2.imread(path_str)
    if image is None:
        raise ValueError(f"Could not read image file: {file_path}")
    return image
