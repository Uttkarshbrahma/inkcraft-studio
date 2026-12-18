"""End-to-end smoke test for InkCraft core & FastAPI backend."""

import asyncio
from backend.database import SessionLocal
from backend.main import (
    create_demo_pack,
    delete_pack,
    detect_paper_lines,
    download_grid_template,
    health,
    render_text_on_paper,
)


async def run_e2e() -> None:
    assert health()["status"] == "ok"

    tpl = download_grid_template()
    assert "handwriting_grid_template" in str(tpl.path)

    db = SessionLocal()
    try:
        pack = await create_demo_pack(name="Test Demo Pack", db=db)
        pack_id = pack["id"]
        assert pack["glyph_count"] >= 140, f"Expected >=140 glyphs, got {pack['glyph_count']}"

        detect = await detect_paper_lines(
            use_demo_paper=True, paper_style="college_ruled", warp_page=False, file=None
        )
        assert detect["lines_detected"] >= 15

        render = await render_text_on_paper(
            pack_id=pack_id,
            text="hello world! testing 2026.",
            ink_color="#1A3A8A",
            jitter=0.55,
            letter_scale=1.0,
            word_spacing=1.0,
            letter_spacing=1.0,
            slant_deg=0.0,
            baseline_shift=0,
            ink_opacity=1.0,
            margin_offset=0,
            skip_top_lines=0,
            scan_shadow=True,
            show_page_numbers=True,
            format_headings=True,
            warp_page=False,
            use_demo_paper=True,
            paper_style="college_ruled",
            file=None,
            db=db,
        )
        assert render["chars_rendered"] >= 20
        assert render["output_url"].startswith("/files/outputs/")
        assert render["pdf_url"].endswith(".pdf")

        await delete_pack(pack_id=pack_id, db=db) if asyncio.iscoroutinefunction(delete_pack) else delete_pack(pack_id=pack_id, db=db)
        print(
            f"E2E PASSED: extracted {pack['glyph_count']} glyphs, "
            f"detected {detect['lines_detected']} lines, "
            f"rendered {render['chars_rendered']} chars -> {render['output_url']}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(run_e2e())
