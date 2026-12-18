"""Live HTTP integration test against running FastAPI (8000) and Vite (5175)."""

import io
import json
import urllib.request
import zipfile
from pathlib import Path

BASE = "http://127.0.0.1:8000"


def post_multipart(url: str, fields=None, files=None) -> dict:
    boundary = "----InkCraftBoundary789"
    body = bytearray()
    for k, v in (fields or {}).items():
        body.extend(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        )
    for k, (fname, data, ctype) in (files or {}).items():
        body.extend(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
        )
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        url,
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main() -> None:
    # 1. Clean up stale packs if present
    for pid in ("da33185988", "a26a6c0d14"):
        req = urllib.request.Request(f"{BASE}/api/packs/{pid}", method="DELETE")
        try:
            urllib.request.urlopen(req, timeout=5)
            print("Deleted stale pack:", pid)
        except Exception:
            pass

    # 2. Check active pack
    packs = json.loads(urllib.request.urlopen(f"{BASE}/api/packs", timeout=5).read())
    assert len(packs) >= 1
    pack_id = packs[0]["id"]
    print("Active pack:", pack_id, packs[0]["name"])

    # 3. Test DOCX extraction
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello from Word document!</w:t></w:r></w:p></w:body></w:document>',
        )
    doc_res = post_multipart(
        f"{BASE}/api/text/extract-doc",
        files={
            "file": (
                "notes.docx",
                docx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert "Hello from Word document!" in doc_res["text"]
    print("DOCX extract OK:", doc_res)

    # 4. Test multi-page auto-cloning + PDF export
    long_text = "\n".join(
        [f"line {i}: writing cleanly word by word across multiple cloned pages!" for i in range(1, 36)]
    )
    mp_res = post_multipart(
        f"{BASE}/api/render",
        fields={
            "pack_id": pack_id,
            "text": long_text,
            "ink_color": "#1A3A8A",
            "jitter": "0.5",
            "letter_scale": "1.0",
            "word_spacing": "1.0",
            "skip_top_lines": "0",
            "scan_shadow": "true",
            "show_page_numbers": "true",
            "use_demo_paper": "true",
            "paper_style": "college_ruled",
        },
    )
    assert mp_res["page_count"] >= 2, f"Expected >=2 pages, got {mp_res['page_count']}"
    pdf_bytes = urllib.request.urlopen(f"{BASE}{mp_res['pdf_url']}", timeout=10).read()
    assert pdf_bytes[:4] == b"%PDF"
    print("Multi-page + PDF OK:", mp_res["page_count"], "pages, PDF bytes:", len(pdf_bytes))

    # 5. Test real uploaded college paper with max adjustment params
    paper_bytes = Path("data/uploads/paper_b8e100552f.jpeg").read_bytes()
    real_res = post_multipart(
        f"{BASE}/api/render",
        fields={
            "pack_id": pack_id,
            "text": "hello! this is written cleanly on real college paper.",
            "ink_color": "#1A3A8A",
            "jitter": "0.5",
            "letter_scale": "1.0",
            "word_spacing": "1.1",
            "letter_spacing": "1.05",
            "slant_deg": "-3",
            "baseline_shift": "0",
            "ink_opacity": "0.95",
            "margin_offset": "4",
            "skip_top_lines": "1",
            "scan_shadow": "false",
            "show_page_numbers": "true",
            "use_demo_paper": "false",
        },
        files={"file": ("college.jpeg", paper_bytes, "image/jpeg")},
    )
    print("Real paper render OK:", real_res["output_url"], "lines_used:", real_res["lines_used"])

    # 6. Test freeform handwriting sample scanner (/api/packs/scan-sample)
    from PIL import Image, ImageDraw, ImageFont
    sample_img = Image.new("RGB", (1100, 260), (248, 246, 240))
    draw = ImageDraw.Draw(sample_img)
    font = ImageFont.truetype("C:/Windows/Fonts/segoepr.ttf", 48) if Path("C:/Windows/Fonts/segoepr.ttf").exists() else ImageFont.load_default()
    draw.text((40, 40), "the quick brown fox", fill=(20, 40, 120), font=font)
    draw.text((40, 130), "jumps over 123 ! ?", fill=(20, 40, 120), font=font)
    buf = io.BytesIO()
    sample_img.save(buf, format="PNG")
    scan_res = post_multipart(
        f"{BASE}/api/packs/scan-sample",
        fields={"name": "Test Cloned Sample", "transcript": "the quick brown fox jumps over 123 ! ?"},
        files={"file": ("sample.png", buf.getvalue(), "image/png")},
    )
    assert scan_res["glyph_count"] >= 15
    assert "slant_deg" in scan_res["style_dna"]
    print("Sample scanner OK:", scan_res["style_dna"])

    # 7. Test multi-photo incremental cloning (/api/packs/{id}/scan-more)
    more_res = post_multipart(
        f"{BASE}/api/packs/{scan_res['id']}/scan-more",
        fields={"transcript": "the lazy dog"},
        files={"file": ("sample2.png", buf.getvalue(), "image/png")},
    )
    assert more_res["glyph_count"] > scan_res["glyph_count"]
    print("Scan-more OK: glyph_count grew from", scan_res["glyph_count"], "to", more_res["glyph_count"])

    # 8. Test programmatic sketchy diagram + render onto real college paper
    diag_gen = post_multipart(
        f"{BASE}/api/diagrams/generate",
        fields={
            "pack_id": pack_id,
            "kind": "flowchart",
            "spec": "input -> process -> output",
            "ink_color": "#1A3A8A",
        },
    )
    assert diag_gen["diagram_id"].startswith("diag_")
    print("Diagram generate OK:", diag_gen)

    # 9. Test diagram scanner (/api/diagrams/scan)
    diag_scan_img = Image.new("RGB", (500, 300), (245, 245, 245))
    d2 = ImageDraw.Draw(diag_scan_img)
    for y in range(40, 280, 40):
        d2.line([(10, y), (490, y)], fill=(190, 210, 235), width=1)
    d2.rectangle([(80, 70), (210, 170)], outline=(25, 35, 95), width=4)
    d2.line([(210, 120), (310, 120)], fill=(25, 35, 95), width=4)
    d2.rectangle([(310, 70), (430, 170)], outline=(25, 35, 95), width=4)
    dbuf = io.BytesIO()
    diag_scan_img.save(dbuf, format="PNG")
    diag_scan = post_multipart(
        f"{BASE}/api/diagrams/scan",
        fields={"ink_color": "#1A3A8A"},
        files={"file": ("sketch.png", dbuf.getvalue(), "image/png")},
    )
    assert diag_scan["diagram_id"].startswith("diag_")
    print("Diagram scan OK:", diag_scan)

    # 10. Render text + generated diagram onto real college paper
    combo_res = post_multipart(
        f"{BASE}/api/render",
        fields={
            "pack_id": pack_id,
            "text": "system pipeline overview:\n[DIAGRAM]\nthis flowchart was drawn with cloned handwriting!",
            "ink_color": "#1A3A8A",
            "skip_top_lines": "1",
            "use_demo_paper": "false",
            "diagram_id": diag_gen["diagram_id"],
            "diagram_lines_span": "7",
            "diagram_align": "center",
        },
        files={"file": ("college.jpeg", paper_bytes, "image/jpeg")},
    )
    print("Text + Diagram render OK:", combo_res["output_url"])

    urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/packs/{scan_res['id']}", method="DELETE"), timeout=5)


if __name__ == "__main__":
    main()
