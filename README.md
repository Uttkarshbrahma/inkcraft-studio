# InkCraft — Handwriting Studio

Full-stack handwriting extraction and realistic paper rendering application built with **Python (FastAPI + OpenCV + Pillow + SQLite)** and **React (TypeScript + Vite + Tailwind CSS)**.

## Project Structure

- `core/grid_extractor.py` — Printable 88-cell collection grid generator, corner alignment, adaptive thresholding, and transparent RGBA glyph extraction.
- `core/page_mapper.py` — Page boundary detection, 4-corner perspective warp, shadow normalization, Hough Line Transform line mapping, and left-margin detection.
- `core/renderer.py` — Word wrapping, multi-variation character selection, natural human jitter (scale, tilt, baseline drift, kerning), ink recoloring, and Multiply blending.
- `backend/main.py` & `backend/database.py` — FastAPI REST API + SQLite persistence (`data/handwriting.db`).
- `frontend/` — React + TypeScript + Tailwind Studio UI.
- `detect_lines.py` — Standalone CLI script for Phase 2 line detection.

## Running Locally

### 1. Start the Backend (FastAPI)
```powershell
uvicorn backend.main:app --reload --port 8000
```
API docs are available at `http://127.0.0.1:8000/docs`.

### 2. Start the Frontend (React + Vite)
```powershell
cd frontend
npm run dev
```
Open `http://localhost:5173` in your browser.
