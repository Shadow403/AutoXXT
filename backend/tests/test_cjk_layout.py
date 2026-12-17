"""中文禁则换行工具测试。"""
from __future__ import annotations

from app.services.cjk_layout import NO_END, NO_START, kinsoku_units, wrap_cjk_text

_TEXT = (
    "在选修这门课之前，我对“心理健康”四个字的理解其实很狭窄。"
    "我以为它无非就是讲一些情绪调节的小技巧，或者告诉我们要“想开一点”“乐观一点”，"
    "甚至隐隐觉得这类课程不过是走个形式。然而，十七八周的学习下来，"
    "我发现自己当初的判断是多么肤浅。这门课没有给我灌鸡汤，"
    "也没有要求我必须成为一个“积极向上”的人。"
)


def _assert_no_bad_boundaries(lines: list[str], original: str) -> None:
    assert "".join(lines) == original
    for line in lines:
        assert line and line[0] not in NO_START, f"标点落在行首：{line!r}"
        assert line[-1] not in NO_END, f"开括号留在行尾：{line!r}"


def test_wrap_cjk_text_by_uniform_width() -> None:
    lines = wrap_cjk_text(_TEXT, 18, measure=len)
    assert len(lines) > 3
    _assert_no_bad_boundaries(lines, _TEXT)


def test_wrap_cjk_text_variable_width() -> None:
    # 模拟中文字符宽 2、ASCII 宽 1 的字体度量
    def measure(s: str) -> float:
        return sum(1 if ord(c) < 128 else 2 for c in s)

    text = _TEXT + "另外，AI 工具在 2026 年也变得越来越常见（比如 Word、PDF、PPT），你觉得呢？"
    lines = wrap_cjk_text(text, 31, measure=measure)
    _assert_no_bad_boundaries(lines, text)
    assert all(measure(line) <= 31 + 2 for line in lines)


def test_kinsoku_units_glue_punctuation() -> None:
    units = kinsoku_units("你好。“世界”——（测试）！")
    joined = "".join(units)
    assert joined == "你好。“世界”——（测试）！"
    assert all(unit[0] not in NO_START for unit in units)
    assert all(unit[-1] not in NO_END for unit in units)
    assert "。“" in units or any("。" in u for u in units)
    # 开引号“与后面文字粘在同一单元，句号粘在前面文字后
    assert not any(u == "。" for u in units)
