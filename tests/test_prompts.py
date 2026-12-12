"""추천 프롬프트 검사 — 카테고리·문장·스타일·LoRA 트리거."""
from __future__ import annotations

from sandart import prompts as pr


def test_six_categories_of_scene_prompts() -> None:
    cats = [c for c in pr.CATEGORIES if c.key != "i2v"]
    assert len(cats) == 6
    assert pr.count() >= 24
    assert len(pr.scene_ideas()) == 24          # 6갈래 × 4개
    for c in cats:
        assert len(c.ideas) >= 3, c.title
        assert c.title and c.desc and c.icon


def test_every_idea_has_korean_title_and_english_prompt() -> None:
    keys = set()
    for idea in pr.all_ideas():
        assert idea.key not in keys, f"키 중복: {idea.key}"
        keys.add(idea.key)
        assert any("\uac00" <= ch <= "\ud7a3" for ch in idea.title), idea.title   # 한글 제목
        assert idea.desc
        assert idea.prompt and idea.prompt.isascii(), idea.key                    # 영어 프롬프트


def test_i2v_prompts_carry_motion() -> None:
    ideas = pr.i2v_ideas()
    assert len(ideas) == 4
    for idea in ideas:
        assert idea.motion, idea.key
        assert idea.motion.isascii()
    joined = " ".join(i.title for i in ideas)
    for word in ("인물", "풍경", "손", "모래"):
        assert word in joined


def test_common_negative_matches_guide() -> None:
    for word in ("3d render", "plastic", "glossy", "neon", "water", "oil painting",
                 "cartoon", "anime", "blurry", "deformed hands", "extra fingers",
                 "camera shake", "zooming"):
        assert word in pr.COMMON_NEGATIVE, word
    assert pr.build_negative("classic", motion=True) == pr.COMMON_NEGATIVE
    assert ", water," not in pr.build_negative("classic", motion=False)   # 물은 빼고 쓴다(바다 장면)


def test_build_prompt_combines_style_idea_and_extra() -> None:
    idea = pr.find_idea("sea-sunset")
    prompt = pr.build_prompt("모래로 그린 겨울 바다", "gold", idea)
    assert pr.style("gold")["prefix"] in prompt
    assert idea.prompt in prompt
    assert "겨울 바다" in prompt
    assert prompt.index(pr.style("gold")["prefix"]) < prompt.index(idea.prompt)


def test_build_prompt_adds_triggers_and_lora_tag() -> None:
    prompt = pr.build_prompt("a cat", "classic", None, triggers=["ral-sand"], lora="sanddrawing",
                             lora_weight=0.7)
    assert prompt.startswith("ral-sand")
    assert prompt.endswith("<lora:sanddrawing:0.70>")


def test_style_choices_round_trip() -> None:
    for key, info in pr.STYLES.items():
        assert pr.style_key(info["label"]) == key
        assert info["prefix"]
    assert pr.style_choices()[0] == pr.STYLES[pr.DEFAULT_STYLE]["label"]
    assert pr.style_key("없는 스타일") == pr.DEFAULT_STYLE


def test_lora_trigger_words() -> None:
    assert "ral-sand" in pr.LORA_TRIGGER_WORDS
    assert "A sanddrawing of" in pr.LORA_TRIGGER_WORDS
    assert "artsandtexture" in pr.LORA_TRIGGER_WORDS
    tagged = pr.apply_lora("a sand castle", "ral-sand")
    assert tagged.endswith("<lora:ral-sand:0.80>")
    assert pr.apply_lora(tagged, "other") == tagged          # 두 번 붙지 않는다
