"""终端截图渲染。

把「提示符 + 命令 + 输出」渲染成黑底绿字的终端样式 PNG，
用于实验报告里「每一步截图」的模拟生成（无需真实 SSH 执行）。
样式与 FK_HW 项目一致：暗底 + 绿色 prompt + 白色命令 + 灰色输出。
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.core.settings import get_settings

# 渲染参数
FONT_SIZE = 15
LINE_H = 22
PAD_X = 18
PAD_Y = 14
CONTENT_W = 920
MIN_IMG_W = 320


def clean_output(s: str | None) -> str:
    """清理终端输出：去 ANSI 转义、展开 tab、统一换行。"""
    if s is None:
        return ""
    s = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", s)
    s = re.sub(r"\x1b\][^\x07]*(\x07|\x1b\\)", "", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")

    def expand(line: str) -> str:
        out: list[str] = []
        col = 0
        for ch in line:
            if ch == "\t":
                sp = 8 - (col % 8)
                out.append(" " * sp)
                col += sp
            else:
                out.append(ch)
                col += 2 if ord(ch) > 0x2E7F else 1
        return "".join(out)

    return "\n".join(expand(l) for l in s.split("\n"))


def _wrap_line(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, maxw: int) -> list[str]:
    if draw.textlength(text, font=font) <= maxw:
        return [text]
    lines: list[str] = []
    cur = ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > maxw:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def render_transcript(exchanges: list[dict], out_path: str | Path) -> str:
    """按真实先后顺序渲染多段交互「提示符 + 输入 + 输出」。

    每个 exchange: {"prompt": 提示符, "cmd": 输入命令, "output": 该命令输出}。
    - exchanges 之间输出与下一条命令按顺序交错（适配 bc、mysql、read、多命令 shell）；
    - prompt 为空字符串表示该行没有提示符（如 bc 交互输入）；
    - MySQL 客户端中未以分号结束的多行 SQL 自动使用 ``    -> `` 续行提示符；
    - prompt 字段省略时沿用上一条提示符。
    """
    font_path = get_settings().terminal_font_path
    font = ImageFont.truetype(font_path, FONT_SIZE)
    tmp = Image.new("RGB", (10, 10))
    td = ImageDraw.Draw(tmp)
    maxw = CONTENT_W - PAD_X * 2
    rows: list[tuple[str, str, str]] = []  # (kind: cmd/plain/cont/output, prompt, text)
    inherited_prompt = ""
    for raw_ex in exchanges or []:
        if not isinstance(raw_ex, dict):
            continue
        ex = raw_ex
        if "prompt" in ex and ex.get("prompt") is not None:
            prompt = str(ex.get("prompt") or "")
        else:
            prompt = inherited_prompt
        if prompt and not prompt.endswith(" "):
            prompt += " "
        inherited_prompt = prompt
        cmd_text = clean_output(str(ex.get("cmd") or "")).strip("\n")
        mysql_mode = "mysql>" in prompt
        terminated = True
        if cmd_text:
            for li, raw_line in enumerate(cmd_text.split("\n")):
                line = raw_line.rstrip()
                line_prompt = prompt
                if mysql_mode and li > 0 and not terminated:
                    line_prompt = "    -> "
                if line_prompt:
                    full = line_prompt + line
                    wrapped = _wrap_line(td, full, font, maxw)
                    for wi, wl in enumerate(wrapped):
                        if wi == 0:
                            rows.append(("cmd", line_prompt, wl[len(line_prompt):]))
                        else:
                            rows.append(("cont", "", wl))
                else:
                    wrapped = _wrap_line(td, line, font, maxw)
                    for wl in wrapped:
                        rows.append(("plain", "", wl))
                if mysql_mode:
                    stripped = line.strip()
                    terminated = (
                        stripped.endswith(";")
                        or stripped.endswith("\\g")
                        or stripped.endswith("\\G")
                        or stripped.lower() in {"exit", "quit", "\\q"}
                    )
        body = clean_output(str(ex.get("output") or "")).rstrip("\n")
        if body:
            for bl in body.split("\n"):
                for wl in _wrap_line(td, bl, font, maxw):
                    rows.append(("output", "", wl))

    if not rows:
        rows = [("output", "", " ")]

    widest = max(
        td.textlength((row[1] + row[2]) if row[0] == "cmd" else row[2], font=font)
        for row in rows
    )
    img_w = int(widest) + PAD_X * 2 + 4
    img_w = max(img_w, MIN_IMG_W)
    img_h = len(rows) * LINE_H + PAD_Y * 2

    img = Image.new("RGB", (img_w, img_h), (30, 30, 30))
    d = ImageDraw.Draw(img)
    y = PAD_Y
    green = (74, 246, 38)
    white = (238, 238, 238)
    gray = (204, 204, 204)
    for kind, prompt, text in rows:
        if kind == "cmd":
            pw = td.textlength(prompt, font=font)
            d.text((PAD_X, y), prompt, font=font, fill=green)
            d.text((PAD_X + pw, y), text, font=font, fill=white)
        elif kind in {"cont", "plain"}:
            d.text((PAD_X, y), text, font=font, fill=white)
        else:
            d.text((PAD_X, y), text, font=font, fill=gray)
        y += LINE_H
    img.save(str(out_path))
    return str(out_path)


def render_terminal(prompt: str, cmd: str, output: str, out_path: str | Path) -> str:
    """渲染「提示符 + 命令 + 输出」终端截图，支持多行命令，返回输出路径。"""
    return render_transcript(
        [{"prompt": prompt, "cmd": cmd, "output": output}], out_path
    )


def _render_vim_editor(filename: str, lines: list[str], out_path: str | Path) -> str:
    """画一个简洁的 vim 编辑器模拟画面，展示脚本内容（带行号与底部状态栏）。"""
    font_path = get_settings().terminal_font_path
    font = ImageFont.truetype(font_path, FONT_SIZE)
    status_font = ImageFont.truetype(font_path, 13)
    tmp = Image.new("RGB", (10, 10))
    td = ImageDraw.Draw(tmp)
    code_lines = [str(x) for x in (lines or [])]
    maxw = max([td.textlength(x, font=font) for x in code_lines] or [0])
    img_w = int(max(560, min(CONTENT_W + 20, maxw + 84)))
    max_code_w = img_w - 70
    # 太长的代码行折行显示（不改变原文，只用于渲染）
    wrapped: list[tuple[int | None, str]] = []
    for idx, line in enumerate(code_lines, 1):
        parts = _wrap_line(td, line, font, max_code_w) if line else [""]
        for pi, part in enumerate(parts):
            wrapped.append((idx if pi == 0 else None, part))
    visible_rows = max(len(wrapped), 6)
    header_h = 10
    line_h = 22
    status_h = 28
    img_h = header_h + visible_rows * line_h + 12 + status_h
    img = Image.new("RGB", (img_w, img_h), (24, 26, 31))
    d = ImageDraw.Draw(img)
    y = header_h
    for line_no, text in wrapped:
        if line_no is not None:
            num = str(line_no)
            nw = d.textlength(num, font=font)
            d.text((54 - nw, y), num, font=font, fill=(198, 160, 70))
            d.text((68, y), text, font=font, fill=(230, 232, 235))
        else:
            d.text((68, y), text, font=font, fill=(230, 232, 235))
        y += line_h
    for _ in range(max(0, visible_rows - len(wrapped))):
        d.text((62, y), "~", font=font, fill=(90, 110, 140))
        y += line_h
    status_y = img_h - status_h
    d.rectangle((0, status_y, img_w, img_h), fill=(46, 54, 66))
    d.rectangle((0, status_y, 68, img_h), fill=(40, 44, 52))
    total_chars = sum(len(x) for x in code_lines)
    status = f'{filename}   {len(code_lines)}L, {total_chars}C   written'
    d.text((78, status_y + 5), status, font=status_font, fill=(220, 224, 230))
    img.save(str(out_path))
    return str(out_path)


def render_vim_session(
    filename: str,
    lines: list[str],
    exchanges: list[dict],
    out_path: str | Path,
) -> str:
    """渲染「vim 编辑脚本画面 + 运行命令/输出」为同一张完整步骤截图。"""
    with tempfile.TemporaryDirectory(prefix="xxt_vim_") as td:
        ed_path = Path(td) / "editor.png"
        _render_vim_editor(filename or "script.sh", lines, ed_path)
        if not exchanges:
            Image.open(ed_path).save(str(out_path))
            return str(out_path)
        sh_path = Path(td) / "shell.png"
        render_transcript(exchanges, sh_path)
        ed = Image.open(ed_path).convert("RGB")
        sh = Image.open(sh_path).convert("RGB")
        gap = 8
        width = max(ed.width, sh.width)
        canvas = Image.new("RGB", (width, ed.height + gap + sh.height), (30, 30, 30))
        canvas.paste(ed, ((width - ed.width) // 2, 0))
        canvas.paste(sh, ((width - sh.width) // 2, ed.height + gap))
        canvas.save(str(out_path))
        return str(out_path)


def render_gui_panel(
    title: str, rows: list[str], out_path: str | Path, *, width: int = 880
) -> str:
    """渲染「图形界面/系统设置」类模拟截图。

    实验报告里有些任务不是终端命令（如打开 Windows「网络连接」启用 VMnet1/VMnet8），
    用终端黑框加中文说明会明显失真；这里画一个浅色 Windows 设置窗口风格面板，
    标题栏 + 多行状态项，状态为「已启用/已连接」的项以绿色标记。
    """
    font_path = get_settings().terminal_font_path
    title_font = ImageFont.truetype(font_path, 16)
    body_font = ImageFont.truetype(font_path, 15)
    small_font = ImageFont.truetype(font_path, 12)
    pad = 16
    bar_h = 42
    row_h = 44
    clean_rows = [str(r).strip() for r in rows if str(r).strip()]
    if not clean_rows:
        clean_rows = ["完成设置"]
    # 超长行自动换行（粗略按字符数，保持两行以内）
    wrapped_rows: list[list[str]] = []
    for r in clean_rows:
        text_w = width - pad * 2 - 24 - 24 - 86
        lines: list[str] = []
        cur = ""
        for ch in r:
            if cur and len(cur) * 15 > text_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        wrapped_rows.append(lines[:3] or [""])

    heights = [max(row_h, 26 + 22 * len(lines)) for lines in wrapped_rows]
    img_h = bar_h + 14 + sum(heights) + 14
    img = Image.new("RGB", (width, img_h), (242, 244, 247))
    d = ImageDraw.Draw(img)
    # 外框
    d.rounded_rectangle((1, 1, width - 2, img_h - 2), radius=12, fill=(246, 247, 249), outline=(205, 210, 217), width=1)
    # 标题栏
    d.rounded_rectangle((1, 1, width - 2, bar_h + 10), radius=12, fill=(233, 236, 240))
    d.rectangle((1, bar_h, width - 2, bar_h + 10), fill=(246, 247, 249))
    d.line((1, bar_h, width - 2, bar_h), fill=(216, 220, 226), width=1)
    # 窗口图标（简单蓝色小方块）和标题
    d.rounded_rectangle((pad, 12, pad + 18, 30), radius=3, fill=(43, 120, 228))
    d.text((pad + 28, 12), title or "系统设置", font=title_font, fill=(31, 35, 41))
    # 右上角窗口按钮
    for j, _ in enumerate(("min", "max", "close")):
        cx = width - pad - 16 - j * 28
        d.ellipse((cx - 5, 16, cx + 5, 26), outline=(120, 127, 137), width=1)
        if j == 2:
            d.line((cx - 3, 18, cx + 3, 24), fill=(120, 127, 137), width=1)
            d.line((cx + 3, 18, cx - 3, 24), fill=(120, 127, 137), width=1)
    # 每一行：图标 + 文本 + 右侧状态标签
    y = bar_h + 14
    for idx, (lines, h) in enumerate(zip(wrapped_rows, heights)):
        d.rounded_rectangle((pad, y, width - pad, y + h - 6), radius=8, fill=(255, 255, 255), outline=(229, 232, 236), width=1)
        cy = y + (h - 6) // 2
        # 左侧蓝色圆点/勾选图标
        d.ellipse((pad + 14, cy - 10, pad + 34, cy + 10), fill=(43, 120, 228))
        d.line((pad + 19, cy + 1, pad + 23, cy + 5, pad + 30, cy - 4), fill=(255, 255, 255), width=2)
        row_text = clean_rows[idx]
        status = ""
        for token in ("已启用", "已连接", "已开启", "已运行", "正常"):
            if token in row_text:
                status = token
                break
        tx = pad + 48
        ty = cy - (len(lines) * 22) // 2
        for li, line in enumerate(lines):
            # 去掉末尾状态词，避免与右侧标签重复（保留其余描述）
            if li == len(lines) - 1 and status and line.rstrip().endswith(status):
                line = line.rstrip()[: -len(status)].rstrip()
            if line:
                d.text((tx, ty + li * 22), line, font=body_font, fill=(38, 43, 51))
        if status:
            pill_w = 72
            px = width - pad - 16 - pill_w
            d.rounded_rectangle((px, cy - 12, px + pill_w, cy + 12), radius=11, fill=(226, 246, 232), outline=(155, 216, 172), width=1)
            tw = d.textlength(status, font=small_font)
            d.text((px + (pill_w - tw) / 2, cy - 8), status, font=small_font, fill=(35, 132, 72))
        y += h
    img.save(str(out_path))
    return str(out_path)
