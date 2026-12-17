"""文本显示规范化：把中文常用字体无法渲染的符号转为可读 ASCII/中文占位。

主要处理 AI 输出、学习通题目/通知里常见的：
- 方框/勾选符号：□ ☐ ■ ☑ ✓ ✔ ✗ ✘ ✅ ❌ 等 → [ ] / [√] / [×] / [x]
- 星星、圆点等装饰符号 → * / ·
- Emoji、私用区、替换字符、控制字符、零宽字符 → 移除
保留正常中文、英文、Markdown 标记、常见箭头/数学符号。
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

_REPLACEMENTS: dict[str, str] = {
    # 未勾选方框
    "□": "[ ]",
    "☐": "[ ]",
    "▢": "[ ]",
    "◻": "[ ]",
    "◽": "[ ]",
    "▫": "[ ]",
    "⬜": "[ ]",
    "❑": "[ ]",
    "❒": "[ ]",
    "▭": "[ ]",
    "▯": "[ ]",
    # 已勾选 / 已确认
    "☑": "[√]",
    "✅": "[√]",
    "✓": "[√]",
    "✔": "[√]",
    # 已勾选为叉 / 取消
    "☒": "[×]",
    "✗": "[×]",
    "✘": "[×]",
    "❌": "[×]",
    # 实心方块类
    "■": "[x]",
    "◼": "[x]",
    "◾": "[x]",
    "▪": "[x]",
    "▣": "[x]",
    "⬛": "[x]",
    # 星星 / 装饰
    "★": "*",
    "☆": "*",
    "✦": "*",
    "✧": "*",
    "⭐": "*",
    "🌟": "*",
    "✪": "*",
    "✫": "*",
    "✬": "*",
    "✭": "*",
    "✮": "*",
    "✯": "*",
    "✰": "*",
    # 圆点 / 菱形
    "●": "·",
    "○": "·",
    "◆": "·",
    "◇": "·",
    "◎": "·",
    "◉": "·",
    "❖": "·",
    "•": "·",
    # 常见提示符号
    "⚠": "[注意]",
    "❗": "!",
    "❓": "?",
    "‼": "!!",
    "⁉": "!?",
}

_ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F, 0xFEFF}
_ANSWER_PREFIX_RE = re.compile(r"^(?:答\s*[：:]\s*)+")


def normalize_text(value: Any) -> str:
    """规范化单个字符串，返回不会出现方框/Emoji 乱码的文本。"""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    for ch in text:
        if ch in _REPLACEMENTS:
            out.append(_REPLACEMENTS[ch])
            continue
        cp = ord(ch)
        if cp == 0xFFFD or cp in _ZERO_WIDTH:
            continue
        if cp in range(0xE000, 0xF900) or cp in range(0xE0000, 0xE0080):
            # 私用区 / 标签字符
            continue
        category = unicodedata.category(ch)
        if category in {"Cc", "Cf", "Cs", "Co", "Cn"} and ch not in {"\n", "\t"}:
            continue
        # 剩余几何图形、杂项符号、Dingbats、Emoji：中文常用字体缺字时显示为方框，移除
        if 0x25A0 <= cp <= 0x25FF:
            continue
        if 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF or 0x1F000 <= cp <= 0x1FAFF:
            continue
        out.append(ch)
    normalized = "".join(out)
    # 某些 AI 回答会自带「答：」前缀，而作业模板/报告又会再加一次；统一收敛为一个
    normalized = re.sub(r"(答\s*[：:])(?:\s*答\s*[：:])+", r"\1", normalized)
    # 行尾多余空格收敛，避免替换符号后产生长串空白
    normalized = re.sub(r"[ \t]+\n", "\n", normalized)
    return normalized


def strip_answer_prefix(value: Any) -> str:
    """去掉答案开头的「答：」/「答:」前缀（可能重复出现多次）。"""
    return _ANSWER_PREFIX_RE.sub("", str(value or "").strip()).strip()


def normalize_data(value: Any) -> Any:
    """递归规范化 dict/list 中的所有字符串值（用于报告、任务、API 输出）。"""
    if isinstance(value, str):
        return normalize_text(value)
    if isinstance(value, list):
        return [normalize_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(normalize_data(item) for item in value)
    if isinstance(value, dict):
        return {key: normalize_data(item) for key, item in value.items()}
    return value
