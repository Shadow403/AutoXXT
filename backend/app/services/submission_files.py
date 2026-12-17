"""提交文件生成：把 AI 作答内容生成为 PDF / DOCX / TXT / Markdown 实际文件。"""
from __future__ import annotations

import asyncio
import html
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.student_profile import (
    apply_student_placeholders,
    resolve_filename_pattern,
)
from app.services.text_normalize import normalize_text
from app.utils.logger import logger


FORMAT_ALIASES: dict[str, str] = {
    "pdf": "pdf",
    ".pdf": "pdf",
    "word": "docx",
    "doc": "docx",
    "docx": "docx",
    "wps": "docx",
    ".docx": "docx",
    ".doc": "docx",
    "txt": "txt",
    "text": "txt",
    ".txt": "txt",
    "纯文本": "txt",
    "md": "md",
    "markdown": "md",
    ".md": "md",
}

MIME_TYPES: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

EXTENSIONS: dict[str, str] = {"pdf": "pdf", "docx": "docx", "txt": "txt", "md": "md"}


def normalize_format(value: str) -> str:
    key = str(value or "").strip().lower()
    if key in FORMAT_ALIASES:
        return FORMAT_ALIASES[key]
    raise ValueError(f"不支持的提交文件格式：{value!r}（支持 pdf / docx / txt / md）")


def sanitize_filename(name: str) -> str:
    """清理非法路径字符，保留中文、字母、数字、下划线、连字符与加号。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "-", str(name or ""))
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = cleaned.strip(" .-")
    return cleaned or "作业"


def _font_east_asia(run: Any, name: str = "宋体") -> None:
    from docx.oxml.ns import qn

    run.font.name = "Times New Roman"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)


def _add_docx_inline(paragraph: Any, text: str, size_pt: float | None = None) -> None:
    """写入带 **粗体** 行内标记的段落。"""
    from docx.shared import Pt

    text = normalize_text(text)
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    for part in parts:
        if not part:
            continue
        bold = part.startswith("**") and part.endswith("**") and len(part) > 4
        content = part[2:-2] if bold else part
        run = paragraph.add_run(content)
        run.bold = bold or None
        if size_pt:
            run.font.size = Pt(size_pt)
        _font_east_asia(run, "宋体")


def build_docx_document(
    title: str,
    content: str,
    out_path: Path,
    profile: dict[str, Any],
) -> str:
    """把生成内容渲染为排版良好的 DOCX（标题、学生信息、正文/小标题/列表）。"""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    document = docx.Document()
    sections = document.sections
    for section in sections:
        section.top_margin = Cm(2.4)
        section.bottom_margin = Cm(2.4)
        section.left_margin = Cm(2.6)
        section.right_margin = Cm(2.6)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(4)

    title_para = document.add_paragraph()
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_para.paragraph_format.space_after = Pt(10)
    t_run = title_para.add_run(title or "作业")
    t_run.bold = True
    t_run.font.size = Pt(18)
    _font_east_asia(t_run, "黑体")

    meta_bits: list[str] = []
    if str(profile.get("name") or "").strip():
        meta_bits.append(f"姓名：{profile['name']}")
    if str(profile.get("student_id") or "").strip():
        meta_bits.append(f"学号：{profile['student_id']}")
    if str(profile.get("school") or "").strip():
        meta_bits.append(f"学校：{profile['school']}")
    if str(profile.get("major") or "").strip():
        meta_bits.append(f"专业：{profile['major']}")
    if meta_bits:
        meta_para = document.add_paragraph()
        meta_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        m_run = meta_para.add_run("    ".join(meta_bits))
        m_run.font.size = Pt(10.5)
        _font_east_asia(m_run, "宋体")

    lines = (content or "").replace("\r\n", "\n").split("\n")
    paragraph_buffer: list[str] = []

    def flush_paragraph() -> None:
        if not paragraph_buffer:
            return
        text = " ".join(x.strip() for x in paragraph_buffer if x.strip())
        paragraph_buffer.clear()
        if not text:
            return
        p = document.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(24)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_docx_inline(p, text)

    in_code = False
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_paragraph()
            in_code = not in_code
            continue
        if in_code:
            p = document.add_paragraph()
            run = p.add_run(line)
            run.font.name = "Consolas"
            run.font.size = Pt(10)
            continue
        if not stripped:
            flush_paragraph()
            continue
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            flush_paragraph()
            level = len(hm.group(1))
            p = document.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(4)
            _add_docx_inline(p, hm.group(2), size_pt={1: 16, 2: 14.5, 3: 13, 4: 12}.get(level, 12))
            for run in p.runs:
                run.bold = True
            continue
        bm = re.match(r"^\s*[-*+·]\s+(.*)$", line)
        if bm:
            flush_paragraph()
            p = document.add_paragraph(style="List Bullet")
            _add_docx_inline(p, bm.group(1))
            continue
        paragraph_buffer.append(line.strip())
    flush_paragraph()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(out_path))
    return str(out_path)


def _markdown_inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return out


def _is_cjk(ch: str) -> bool:
    if not ch:
        return False
    code = ord(ch)
    return code >= 0x2E80 or ch in "“”‘’…—·－"


def _needs_space_between(prev: str, nxt: str) -> bool:
    """软换行连接时是否需要补空格：中文不补，英文单词之间补一个空格。"""
    if not prev or not nxt:
        return False
    if nxt in "，。、；：？！）》」』】”’…—,.;:?!)]}％%":
        return False
    if prev in "（《「『【“‘([{":
        return False
    if _is_cjk(prev) or _is_cjk(nxt) or prev.isspace() or nxt.isspace():
        return False
    return True


def _join_soft_lines(lines: list[str]) -> str:
    """把同一段落内被模型折行/手动换行的多行文本重新接成自然行文。"""
    joined = ""
    for raw in lines:
        part = raw.strip()
        if not part:
            continue
        if joined and _needs_space_between(joined[-1], part[0]):
            joined += " "
        joined += part
    return joined


def markdown_to_html_fragment(content: str) -> str:
    """把 Markdown 风格文本转成适合打印的 HTML 片段。"""
    content = normalize_text(content)
    lines = content.replace("\r\n", "\n").split("\n")
    blocks: list[str] = []
    buf: list[str] = []
    in_ul = False
    in_code = False
    code_lines: list[str] = []

    def close_ul() -> None:
        nonlocal in_ul
        if in_ul:
            blocks.append("</ul>")
            in_ul = False

    def flush_p() -> None:
        if buf:
            # 单换行视为软换行，由排版器按宽度自然折行；不能保留成 <br>，
            # 否则模型在标点前折行时会出现「。真正」这类标点落在句首的问题。
            joined = _join_soft_lines(buf)
            buf.clear()
            if joined:
                close_ul()
                blocks.append(f"<p>{_markdown_inline(joined)}</p>")

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_p()
            close_ul()
            if in_code:
                blocks.append("<pre>" + html.escape("\n".join(code_lines)) + "</pre>")
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if not stripped:
            flush_p()
            continue
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            flush_p()
            close_ul()
            level = min(4, len(hm.group(1)) + 1)
            blocks.append(f"<h{level}>{_markdown_inline(hm.group(2))}</h{level}>")
            continue
        bm = re.match(r"^\s*[-*+·]\s+(.*)$", line)
        if bm:
            flush_p()
            if not in_ul:
                blocks.append("<ul>")
                in_ul = True
            blocks.append(f"<li>{_markdown_inline(bm.group(1))}</li>")
            continue
        if in_ul:
            flush_p()
            close_ul()
        buf.append(line)
    if in_code and code_lines:
        blocks.append("<pre>" + html.escape("\n".join(code_lines)) + "</pre>")
    flush_p()
    close_ul()
    return "\n".join(blocks)


def build_print_html(
    title: str,
    content: str,
    profile: dict[str, Any],
) -> str:
    title = normalize_text(title)
    content = normalize_text(content)
    meta_bits: list[str] = []
    if str(profile.get("name") or "").strip():
        meta_bits.append(f"姓名：{html.escape(str(profile['name']))}")
    if str(profile.get("student_id") or "").strip():
        meta_bits.append(f"学号：{html.escape(str(profile['student_id']))}")
    if str(profile.get("school") or "").strip():
        meta_bits.append(f"学校：{html.escape(str(profile['school']))}")
    if str(profile.get("major") or "").strip():
        meta_bits.append(f"专业：{html.escape(str(profile['major']))}")
    meta_html = f'<div class="meta">{"　　".join(meta_bits)}</div>' if meta_bits else ""
    body_html = markdown_to_html_fragment(content)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{html.escape(title or "作业")}</title>
<style>
  @page {{ size: A4; margin: 22mm 20mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: "SimSun", "Songti SC", "Noto Serif CJK SC", serif;
         font-size: 12pt; color: #111; line-height: 1.8; margin: 0;
         line-break: strict; word-break: normal; overflow-wrap: break-word; }}
  h1 {{ font-family: "SimHei", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
        text-align: center; font-size: 20pt; margin: 0 0 10pt; letter-spacing: 1px; }}
  h2 {{ font-family: "SimHei", "Microsoft YaHei", sans-serif; font-size: 15pt; margin: 16pt 0 6pt; }}
  h3 {{ font-family: "SimHei", "Microsoft YaHei", sans-serif; font-size: 13pt; margin: 12pt 0 4pt; }}
  h4 {{ font-size: 12pt; margin: 10pt 0 4pt; }}
  .meta {{ text-align: center; font-size: 10.5pt; margin-bottom: 16pt; color: #333; }}
  p {{ margin: 0 0 6pt; text-indent: 2em; text-align: justify; line-break: strict; }}
  li {{ margin: 2pt 0; }}
  ul {{ margin: 4pt 0 8pt 24pt; padding: 0; }}
  pre {{ white-space: pre-wrap; word-break: break-all; background: #f5f5f5;
         padding: 8pt; font-family: Consolas, monospace; font-size: 10pt; }}
  code {{ font-family: Consolas, monospace; }}
  strong {{ font-weight: 700; }}
</style>
</head>
<body>
<h1>{html.escape(title or "作业")}</h1>
{meta_html}
{body_html}
</body>
</html>"""


def _find_browser() -> str | None:
    for env_key in ("SUBMISSION_BROWSER_PATH", "EDGE_PATH", "CHROME_PATH"):
        candidate = os.environ.get(env_key, "").strip()
        if candidate and Path(candidate).exists():
            return candidate
    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    return None


def _print_html_to_pdf_sync(html_text: str, out_path: Path, work_dir: Path) -> None:
    # Edge/Chrome 子进程在部分 Windows 环境下对相对输出/配置路径会挂起，这里统一转绝对路径
    work_dir = Path(work_dir).resolve()
    out_path = Path(out_path).resolve()
    browser = _find_browser()
    if not browser:
        raise RuntimeError(
            "未找到可用的 Edge/Chrome 浏览器，无法生成 PDF。"
            "请安装 Microsoft Edge 或 Chrome，或用环境变量 EDGE_PATH/CHROME_PATH 指定浏览器路径。"
        )
    token = uuid.uuid4().hex[:10]
    html_path = work_dir / f".{out_path.stem}.{token}.html"
    profile_dir = work_dir / f".browser-{token}"
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_text, encoding="utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        try:
            out_path.unlink()
        except OSError:
            pass
    args = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--print-to-pdf-no-header",
        f"--user-data-dir={profile_dir}",
        f"--print-to-pdf={out_path}",
        html_path.resolve().as_uri(),
    ]
    try:
        proc = subprocess.run(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        if not out_path.exists() or out_path.stat().st_size < 10:
            raise RuntimeError(f"浏览器生成 PDF 失败（exit={proc.returncode}）")
        with out_path.open("rb") as fh:
            if not fh.read(5).startswith(b"%PDF"):
                raise RuntimeError("生成的文件不是有效 PDF")
    finally:
        try:
            html_path.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            shutil.rmtree(profile_dir, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass


async def _print_html_to_pdf(html_text: str, out_path: Path, work_dir: Path) -> None:
    await asyncio.to_thread(_print_html_to_pdf_sync, html_text, out_path, work_dir)


def _resolve_output_name(
    filename: str,
    fmt: str,
    profile: dict[str, Any],
    title: str,
) -> str:
    name = str(filename or "").strip()
    name = name.replace("\\", "/").split("/")[-1]
    if not name:
        name = f"{title or '作业'}-{profile.get('name') or '学生'}{profile.get('student_id') or ''}"
    name = apply_student_placeholders(name, profile)
    # 先去掉扩展名，再按格式追加统一扩展名
    suffix = Path(name).suffix
    if suffix.lower() in {".pdf", ".docx", ".doc", ".txt", ".md"}:
        stem = name[: -len(suffix)]
    else:
        stem = name
    if re.search(r"姓名|学号|标题|\{name\}|\{student_id\}", stem):
        stem = resolve_filename_pattern(stem, profile, title)
    if not stem.strip():
        stem = f"{title or '作业'}-{profile.get('name') or '学生'}{profile.get('student_id') or ''}"
    stem = sanitize_filename(stem)
    return f"{stem}.{EXTENSIONS[fmt]}"


async def create_submission_file(
    *,
    fmt: str,
    filename: str = "",
    title: str = "",
    content: str = "",
    profile: dict[str, Any] | None = None,
    out_dir: str | Path,
    source_docx_path: str = "",
    source: str = "ai_tool",
    tool_call_id: str = "",
) -> dict[str, Any]:
    """生成一个实际交付文件并返回元数据。"""
    from app.services.student_profile import load_student_profile

    profile = profile or load_student_profile()
    normalized = normalize_format(fmt)
    title = apply_student_placeholders(title or "", profile).strip() or "作业"
    text = apply_student_placeholders(content or "", profile)
    directory = Path(out_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    out_name = _resolve_output_name(filename, normalized, profile, title)
    out_path = (directory / out_name).resolve()
    if out_path.parent != directory.resolve():
        raise ValueError("非法输出路径")

    if normalized == "txt":
        header = f"{title}\n"
        bits = [f"{label}：{profile.get(field)}" for field, label in (("name", "姓名"), ("student_id", "学号")) if profile.get(field)]
        if bits:
            header += "    ".join(bits) + "\n"
        out_path.write_text(header + "\n" + text, encoding="utf-8")
    elif normalized == "md":
        body = text if text.lstrip().startswith("#") else f"# {title}\n\n{text}"
        out_path.write_text(body, encoding="utf-8")
    elif normalized == "docx":
        if source_docx_path and Path(source_docx_path).exists():
            if Path(source_docx_path).resolve() != out_path:
                shutil.copy2(source_docx_path, out_path)
            else:
                out_path = Path(source_docx_path).resolve()
        else:
            build_docx_document(title, text, out_path, profile)
    elif normalized == "pdf":
        html_text = ""
        if source_docx_path and Path(source_docx_path).exists():
            try:
                from app.services.docx_preview import docx_to_html

                html_text = docx_to_html(source_docx_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning("将已生成的 docx 转 PDF 失败，改用正文重新排版：{}", exc)
        if not html_text:
            html_text = build_print_html(title, text, profile)
        await _print_html_to_pdf(html_text, out_path, directory)
    else:  # pragma: no cover - normalize_format 已拦住
        raise ValueError(f"不支持的格式：{normalized}")

    stat = out_path.stat()
    return {
        "format": normalized,
        "filename": out_name,
        "path": str(out_path),
        "size": stat.st_size,
        "mime": MIME_TYPES[normalized],
        "title": title,
        "source": source,
        "tool_call_id": tool_call_id,
        "created_at": datetime.now().isoformat(),
    }
