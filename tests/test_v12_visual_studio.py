from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from core.lecture_media import (
    CONTENT_MOODS,
    PRESET_BY_ID,
    STYLE_BY_ID,
    VISUAL_PRESETS,
    VISUAL_STYLES,
    _build_visual_html,
    _infer_content_mood,
    _render_html_to_png,
    _render_pillow_fallback_png,
)


def _sample_info(title: str, subtitle: str = "", quote: str = "", doc_title: str = "테스트") -> dict:
    return {
        "title": title,
        "subtitle": subtitle,
        "doc_title": doc_title,
        "pages": "p.1~24",
        "duration": "50분",
        "quote": quote or subtitle,
        "scripture_title": "빌립보서 2:5-8",
        "scripture_body": quote or subtitle,
        "steps": [
            {"no": "01", "title": "발의", "desc": "배경과 근거 정리"},
            {"no": "02", "title": "검토", "desc": "상위 규정 대조"},
            {"no": "03", "title": "의결", "desc": "정족수 확인 후 결정"},
        ],
        "missions": ["하루 한 번 말씀 묵상하기", "작은 순종 실천 기록하기", "소그룹 나눔 준비하기"],
    }


def test_infer_content_mood_distinguishes_all_thematic_moods() -> None:
    assert _infer_content_mood("이겨야 한다 — 신랑이 신부에게 보낸 당부", doc_title="요한계시록1")["id"] == "glory_covenant"
    assert _infer_content_mood("선한 목자의 위로와 회복", doc_title="하나님의 마음")["id"] == "grace_pastoral"
    assert _infer_content_mood("총회 헌법과 위원회 직분 질서", doc_title="시행세칙")["id"] == "order_wisdom"
    assert _infer_content_mood("새벽 빛과 생명의 소망", doc_title="축복의 삶")["id"] == "creation_hope"
    assert _infer_content_mood("십자가의 고난과 회개, 성찬", doc_title="경건의 훈련")["id"] == "cross_reverence"
    assert _infer_content_mood("일반적인 단원 안내", doc_title="개론")["id"] == "narrative_word"
    assert len(CONTENT_MOODS) == 6


def test_all_twelve_art_styles_produce_distinct_html_and_svg_artwork() -> None:
    assert len(VISUAL_STYLES) == 12
    info = _sample_info(
        "이겨야 한다, 이겨야 한다 — 신랑이 신부에게 보낸 한결같은 당부",
        "요한계시록은 러브레터입니다.",
        "보좌에 앉으신 주님께서 이기는 자에게 생명의 면류관을 주십니다.",
        "요한계시록1",
    )
    mood = _infer_content_mood(info["title"], info["subtitle"], info["quote"], info["doc_title"])
    rendered = {}
    for st in VISUAL_STYLES:
        assert st.get("tagline"), f"style {st['id']} missing tagline"
        html = _build_visual_html(
            preset=PRESET_BY_ID["promo_poster"],
            style=st,
            info=info,
            mood=mood,
        )
        assert "SPECIAL LECTURE SERIES" in html
        assert mood["label"] in html
        rendered[st["id"]] = html

    # All 12 style outputs must be unique and carry their distinct signature markers
    assert len(set(rendered.values())) == 12
    assert "skDot_" in rendered["sketchnote"]
    assert "wcBlur1" in rendered["watercolor"]
    assert "pcDrop_" in rendered["paper_craft"]
    assert "risoDot_" in rendered["risograph"]
    assert "ffBlob_" in rendered["friendly_flat"]
    assert "bpGrid_" in rendered["blueprint"]
    assert "sgPane_" in rendered["stained_glass"]
    assert "faGlow_" in rendered["fine_art"]
    assert "wpRay_" in rendered["warm_photo"]
    assert "wcHatch_" in rendered["woodcut"]
    assert "sw_" in rendered["swiss_line"]
    assert "lxGrain" in rendered["clean_vector"]

    # Bright AI style keeps light frosted veil; dark style keeps deep gallery veil
    bright_ai = _build_visual_html(
        PRESET_BY_ID["cover_banner"],
        STYLE_BY_ID["sketchnote"],
        info,
        bg_data_uri="data:image/png;base64,AAAA",
        mood=mood,
    )
    dark_ai = _build_visual_html(
        PRESET_BY_ID["cover_banner"],
        STYLE_BY_ID["blueprint"],
        info,
        bg_data_uri="data:image/png;base64,AAAA",
        mood=mood,
    )
    assert "rgba(255,253,249,0.86)" in bright_ai
    assert "rgba(13,18,28,0.72)" in dark_ai


def test_all_six_presets_have_ratio_native_layouts_and_valid_pillow_fallback(tmp_path: Path) -> None:
    assert len(VISUAL_PRESETS) == 6
    info = _sample_info("총회 헌법과 정관의 구조", "투명한 질서와 지혜", "질서는 사랑의 울타리입니다.", "시행세칙")
    mood = _infer_content_mood(info["title"], info["subtitle"], info["quote"], info["doc_title"])

    expected_markers = {
        "cover_banner": "LEXIA · LECTURE COVER",
        "scripture_card": "SCRIPTURE MEDITATION",
        "key_quote_card": "KEY EXCERPT",
        "promo_poster": "SPECIAL LECTURE SERIES",
        "diagram_visual": "LEXIA · CONCEPT FLOW",
        "weekly_challenge": "WEEKLY PRACTICE",
    }
    for p in VISUAL_PRESETS:
        html = _build_visual_html(p, STYLE_BY_ID["swiss_line"], info, mood=mood)
        assert expected_markers[p["id"]] in html
        out_png = tmp_path / f"fb_{p['id']}.png"
        _render_pillow_fallback_png(out_png, p, STYLE_BY_ID["swiss_line"], info["title"], info["subtitle"], mood=mood)
        assert out_png.exists() and out_png.read_bytes().startswith(b"\x89PNG")
        with Image.open(out_png) as im:
            assert im.size == (p["width"], p["height"])


def test_headless_png_render_preserves_exact_aspect_ratio(tmp_path: Path) -> None:
    p = PRESET_BY_ID["promo_poster"]
    info = _sample_info("이겨야 한다 — 신랑이 신부에게", "요한계시록 러브레터", "끝까지 이기는 믿음", "요한계시록1")
    mood = _infer_content_mood(info["title"], info["subtitle"], info["quote"], info["doc_title"])
    html = _build_visual_html(p, STYLE_BY_ID["fine_art"], info, mood=mood)
    out = tmp_path / "poster.png"
    ok = _render_html_to_png(html, out, p["width"], p["height"])
    if not ok:
        pytest.skip("headless browser not available in this environment")
    assert out.exists() and out.stat().st_size > 15000
    with Image.open(out) as im:
        w, h = im.size
        assert abs((w / h) - (p["width"] / p["height"])) < 0.01


def test_gemini_image_generation_uses_nano_banana_generate_content(tmp_path: Path) -> None:
    import asyncio
    import base64
    from unittest.mock import AsyncMock, MagicMock, patch
    from core.database import Database
    from core.lecture_media import _try_generate_ai_background_ex

    fake_png = b"\x89PNG\r\n\x1a\nfakebytes"
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(fake_png).decode("ascii")}}
                    ]
                }
            }
        ]
    }
    fake_client = AsyncMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.post.return_value = fake_resp

    db = Database(tmp_path / "gm.db")
    mock_cfg = MagicMock()
    mock_cfg.get_api_key.side_effect = lambda p: "test-key" if p == "gemini_api" else ""
    with patch("core.lecture_media.load_ai_config", return_value=mock_cfg), patch(
        "core.lecture_media.httpx.AsyncClient", return_value=fake_client
    ):
        raw, eng, err = asyncio.run(_try_generate_ai_background_ex(db, "botanical art", PRESET_BY_ID["cover_banner"]))
    assert raw == fake_png
    assert eng == "gemini:gemini-3.1-flash-image"
    assert err == ""
    called_url = fake_client.post.call_args.args[0]
    assert "gemini-3.1-flash-image:generateContent" in called_url
