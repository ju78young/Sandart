"""사용 설명서 검사 — 다섯+한 탭의 내용이 빠지지 않았는지.

화면을 띄우지 않고 표(데이터)만 검사한다. 화면 점검은 _shots110.py 스크린샷으로 한다.
"""
from __future__ import annotations

from sandart import manual as m


def test_tabs_exist() -> None:
    keys = [s.key for s in m.MANUAL_TABS]
    assert keys[:4] == ["drawthings", "photo", "text", "video"]
    assert "trouble" in keys
    assert "i2v" in keys
    assert len(m.tab_titles()) == len(m.MANUAL_TABS)
    for s in m.MANUAL_TABS:
        assert s.blocks, s.title


def test_drawthings_tab_covers_setup_and_models() -> None:
    text = m.plain_text("drawthings")
    for word in ("HTTP API Server", "Models", "작업 모델", "LoRA", "모델 맞춤 자동 설정"):
        assert word in text, word
    # 맥미니 M4 추천 모델 표
    table = "\n".join(" | ".join(r) for r in m.MODEL_TABLE_ROWS)
    for model in ("Z-Image Turbo (q8p)", "FLUX.1 [schnell] (8-bit)", "Qwen Image (q8p)",
                  "Juggernaut XL (SDXL)", "SD 1.5"):
        assert model in table, model
    assert m.MODEL_TABLE_ROWS[0][2].startswith("8~12")
    # Draw Things 기본 화면 구성(가이드 1장)
    screen = "\n".join(" | ".join(r) for r in m.SCREEN_TABLE_ROWS)
    for word in ("Settings", "Image Tools", "Version History", "Import"):
        assert word in screen, word


def test_i2v_tab_has_workflow_and_settings() -> None:
    text = m.plain_text("i2v")
    for word in ("Wan 2.1 1.3B", "Wan 2.2 I2V A14B", "SkyReels", "Strength", "100%",
                 "1+4n", "CausVid", "Tiled Decoding", "Server Offload",
                 "Export As Video", "Select Multiple", "마지막 프레임"):
        assert word in text, word
    rows = "\n".join(" | ".join(r) for r in m.I2V_SETTINGS_ROWS)
    assert "16GB" in rows and "24~32GB" in rows
    assert "512×288" in rows and "49~81" in rows
    assert "3.0~5.0" in rows


def test_lora_guide_is_in_manual() -> None:
    text = m.plain_text("drawthings") + m.plain_text("i2v")
    for word in ("ral-sand", "A sanddrawing of", "artsandtexture"):
        assert word in text, word
    assert "Import LoRA" in m.SCREEN_TABLE_ROWS[-1][1] or "Import" in m.SCREEN_TABLE_ROWS[-1][1]


def test_trouble_tab_is_a_checklist() -> None:
    assert m.TROUBLE_ROWS
    assert all(len(r) == 3 for r in m.TROUBLE_ROWS)
    text = m.plain_text("trouble")
    for word in ("404", "HTTP 500", "시간 초과", "돌려주지 않았습니다", "512px"):
        assert word in text, word
    # '연결은 되는데 글로 만들기' 증상이 첫 줄에 있어야 한다
    assert "연결됨" in m.TROUBLE_ROWS[0][0]


def test_plain_text_returns_everything() -> None:
    all_text = m.plain_text()
    for title in m.tab_titles():
        assert title in all_text
    assert len(all_text) > 3000
