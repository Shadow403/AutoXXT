"""模拟学生本人：提示词、占位符与命名规则测试。"""
from __future__ import annotations

from app.services.student_profile import (
    apply_student_placeholders,
    build_persona_prompt,
    profile_to_text,
    resolve_filename_pattern,
)


def _profile() -> dict:
    return {
        "name": "测试学生",
        "student_id": "202600000001",
        "school": "示例大学",
        "major": "网络工程",
        "personality": "慢热但认真",
        "writing_style": "口语化、句子偏短",
        "hobbies": "羽毛球和摄影",
        "growth_experience": "大一时参加过一次编程比赛",
    }


def test_persona_prompt_contains_identity_and_style() -> None:
    p = build_persona_prompt(_profile())
    assert "测试学生" in p
    assert "202600000001" in p
    assert "示例大学" in p
    assert "口语化、句子偏短" in p
    assert "不得自称 AI" in p
    assert "×××" in p  # 提示词里明确禁止留占位符


def test_profile_text_skips_empty_fields() -> None:
    text = profile_to_text(_profile())
    assert "姓名：测试学生" in text
    assert "学号：202600000001" in text
    assert "班级" not in text


def test_apply_student_placeholders() -> None:
    raw = "《自我成长报告》\n姓名：×××    学号：×××\n{姓名} / {学号}"
    out = apply_student_placeholders(raw, _profile())
    assert "姓名：测试学生" in out
    assert "学号：202600000001" in out
    assert "测试学生 / 202600000001" in out
    assert "×××" not in out


def test_resolve_filename_pattern() -> None:
    p = _profile()
    assert resolve_filename_pattern("姓名+学号", p, "期末大报告") == "测试学生202600000001"
    assert resolve_filename_pattern("学号-姓名", p, "") == "202600000001-测试学生"
    assert resolve_filename_pattern("{姓名}_{标题}", p, "期末大报告") == "测试学生_期末大报告"
    assert resolve_filename_pattern("", p, "期末大报告") == "期末大报告-测试学生202600000001"
