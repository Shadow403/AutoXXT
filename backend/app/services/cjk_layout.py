"""中文自然行文换行工具（CJK 禁则处理）。

用途：
- 给 AI 现场脚本（run_submission_script）在 PIL / Canvas / 手动排版 PDF 时复用；
- 保证「，。、；：？！）》」』】”’…—」等标点不出现在行首，
  「（《「『【“‘」等开括号/开引号不留在行尾。

示例（PIL）::

    from app.services.cjk_layout import wrap_cjk_text
    lines = wrap_cjk_text(text, max_width, lambda s: draw.textlength(s, font=body_font))
    for line in lines:
        draw.text((x, y), line, font=body_font, fill="black")
        y += line_height

注意：不要用 `for ch in text: if width > max: break` 这类逐字符硬切，
否则标点会被切到下一行行首。
"""
from __future__ import annotations

import re
from typing import Callable, Iterable

# 不能出现在行首的标点（后置标点）
NO_START: frozenset[str] = frozenset(
    "，。、；：？！）〕］｝》〉」』】”’…—－·.,;:?!:%)]}％‰℃℉"
)
# 不能留在行尾的标点（前置标点）
NO_END: frozenset[str] = frozenset("（〔［｛《〈「『【“‘([{￥$＄£€")

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[._\-/@][A-Za-z0-9]+)*|.", re.S)


def kinsoku_units(text: str) -> list[str]:
    """切成换行最小单元：后置标点粘在前一字符后，前置标点粘在后一字符前。"""
    atoms = _TOKEN_RE.findall(text or "")
    units: list[str] = []
    pending_prefix = ""
    i = 0
    while i < len(atoms):
        atom = atoms[i]
        if not atom:
            i += 1
            continue
        if atom[0] in NO_END:
            pending_prefix += atom
            i += 1
            continue
        unit = pending_prefix + atom
        pending_prefix = ""
        j = i + 1
        while j < len(atoms) and atoms[j] and atoms[j][0] in NO_START:
            unit += atoms[j]
            j += 1
        units.append(unit)
        i = j
    if pending_prefix:
        if units:
            units[-1] += pending_prefix
        else:
            units.append(pending_prefix)
    return units


def _split_oversize(unit: str, max_width: float, measure: Callable[[str], float]) -> list[str]:
    """仅当单个不可分单元本身超宽时才拆分，同时避免标点落行首、开括号留行尾。"""
    lines: list[str] = []
    current = ""
    for ch in unit:
        if current and measure(current + ch) > max_width:
            if ch in NO_START:
                # 标点允许略微悬挂在行尾，绝不挪到下一行行首
                current += ch
                continue
            moved = ""
            if current[-1] in NO_END and len(current) > 1:
                moved = current[-1]
                current = current[:-1]
            if current:
                lines.append(current)
            current = moved + ch
        else:
            current += ch
    if current:
        lines.append(current)
    return lines


def wrap_cjk_text(
    text: str,
    max_width: float,
    measure: Callable[[str], float] | None = None,
) -> list[str]:
    """按显示宽度换行并做中文禁则处理。

    参数：
        text: 单个自然段的文本（不要带换行；多段请先 splitlines 或按段落调用）
        max_width: 行宽上限（与 measure 返回单位一致）
        measure: 可调用对象 ``s -> width``；默认使用字符数（``len``）。
    """
    if measure is None:
        measure = len
    units = kinsoku_units(text)
    lines: list[str] = []
    current = ""
    for unit in units:
        if not current:
            if measure(unit) <= max_width:
                current = unit
            else:
                parts = _split_oversize(unit, max_width, measure)
                lines.extend(parts[:-1])
                current = parts[-1] if parts else ""
            continue
        if measure(current + unit) <= max_width:
            current += unit
            continue
        # 需要换行：单个 unit 已保证不会以禁止行首的标点开头
        if unit and unit[0] in NO_START:
            # 极端兜底：如果仍有标点要在行首，把当前行末字符一起带下去
            if len(current) > 1:
                moved = current[-1]
                current = current[:-1]
                if current:
                    lines.append(current.rstrip())
                current = moved + unit
            else:
                current += unit
            continue
        if current and current[-1] in NO_END:
            moved = current[-1]
            current = current[:-1]
            if current:
                lines.append(current.rstrip())
            current = moved + unit
            continue
        lines.append(current.rstrip())
        current = unit
        if measure(current) > max_width:
            parts = _split_oversize(current, max_width, measure)
            lines.extend(parts[:-1])
            current = parts[-1] if parts else ""
    if current:
        lines.append(current.rstrip())
    return lines
