"""文档在线预览：统一转换成 PDF 字节，让 DOC/DOCX/TXT/MD 等和 PDF 使用同一种预览方式。

转换路径（跨平台/本地可用）：
- DOCX -> docx_to_html（保留字体、字号、缩进、表格、图片） -> Edge/Chrome 打印 PDF
- TXT / Markdown / CSV / JSON / HTML -> HTML -> Edge/Chrome 打印 PDF
- XLSX / PPTX -> 抽取文本 -> 简单文档 HTML -> Edge/Chrome 打印 PDF
- PDF -> 原样返回
- 图片由调用方按 inline 返回（不走 PDF 转换）
结果按内容哈希缓存在 ``<DATA_DIR>/previews/<sha256>.pdf``，重复预览秒开。
"""
from __future__ import annotations

import hashlib
import html as html_lib
import os
import uuid
from pathlib import Path
from typing import Callable

from app.core.settings import get_settings
from app.services.docx_preview import docx_to_html
from app.services.notice_processor import extract_text_from_bytes
from app.services.submission_files import _print_html_to_pdf_sync, markdown_to_html_fragment
from app.services.text_normalize import normalize_text

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".csv", ".json"}
HTML_SUFFIXES = {".html", ".htm"}
SHEET_SLIDE_SUFFIXES = {".xlsx", ".pptx"}
# 预览内容规范化版本：值变化时旧缓存自动失效，避免继续复用含「答：答：」、方框字符的旧 PDF
_PREVIEW_CACHE_REVISION = b"text-normalize-20261216"


class UnsupportedPreviewError(ValueError):
    pass


def _cache_dir() -> Path:
    settings = get_settings()
    base = Path(settings.data_dir)
    if not base.is_absolute():
        base = (Path.cwd() / base).resolve()
    out = base / "previews"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _cache_key(data: bytes, filename: str) -> str:
    h = hashlib.sha256()
    h.update(_PREVIEW_CACHE_REVISION)
    h.update(b"\0")
    h.update((filename or "").encode("utf-8", errors="ignore"))
    h.update(b"\0")
    h.update(data)
    return h.hexdigest()


def _build_cached_pdf(key: str, html_text: str) -> bytes:
    cache = _cache_dir()
    target = cache / f"{key}.pdf"
    if target.exists() and target.stat().st_size > 10:
        try:
            if target.read_bytes()[:5] == b"%PDF-":
                return target.read_bytes()
        except OSError:
            pass
    tmp = cache / f".{key}.{uuid.uuid4().hex[:8]}.pdf"
    try:
        _print_html_to_pdf_sync(html_text, tmp, cache)
        data = tmp.read_bytes()
        try:
            os.replace(tmp, target)
        except OSError:
            pass
        return data
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _text_preview_html(suffix: str, raw: str) -> str:
    raw = normalize_text(raw)
    if suffix in {".md", ".markdown"}:
        body = markdown_to_html_fragment(raw)
    else:
        body = f"<pre>{html_lib.escape(raw)}</pre>"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<style>
  @page {{ size: A4; margin: 20mm 18mm; }}
  body {{ font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 12pt;
         line-height: 1.8; color: #111; margin: 0; padding: 16px; background: #fff;
         line-break: strict; word-break: normal; overflow-wrap: break-word; }}
  pre {{ white-space: pre-wrap; word-break: break-word; margin: 0; font-family: inherit; }}
  p {{ margin: 0 0 8pt; }}
  h1, h2, h3, h4 {{ font-family: "SimHei", "Microsoft YaHei", sans-serif; }}
  table {{ border-collapse: collapse; width: 100%; }}
  td, th {{ border: 1px solid #999; padding: 4px 6px; vertical-align: top; }}
  img {{ max-width: 100%; }}
</style></head><body>{body}</body></html>"""


def _plain_preview_html(title: str, text: str) -> str:
    title = normalize_text(title)
    text = normalize_text(text)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<style>
  @page {{ size: A4; margin: 20mm 18mm; }}
  body {{ font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 11pt;
         line-height: 1.7; color: #111; margin: 0; padding: 16px; background: #fff; }}
  h1 {{ font-size: 15pt; }}
  pre {{ white-space: pre-wrap; word-break: break-word; font-family: inherit; margin: 0; }}
</style></head><body>
<h1>{html_lib.escape(title or "文档预览")}</h1>
<pre>{html_lib.escape(text or "")}</pre>
</body></html>"""


def render_preview_pdf_from_bytes(data: bytes, filename: str) -> bytes:
    """把文件字节转为用于在线预览的 PDF 字节。PDF 原样返回；不支持格式抛 ValueError。"""
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".pdf":
        if not data.startswith(b"%PDF"):
            raise UnsupportedPreviewError("PDF 文件内容无效")
        return data
    key = _cache_key(data, filename)
    if suffix == ".docx":
        try:
            html_text = docx_to_html(data)
        except Exception as exc:  # noqa: BLE001
            raise UnsupportedPreviewError(f"DOCX 解析失败：{exc}") from exc
        return _build_cached_pdf(key, html_text)
    if suffix in TEXT_SUFFIXES:
        raw = data.decode("utf-8", errors="ignore")
        return _build_cached_pdf(key, _text_preview_html(suffix, raw))
    if suffix in HTML_SUFFIXES:
        return _build_cached_pdf(key, data.decode("utf-8", errors="ignore"))
    if suffix in SHEET_SLIDE_SUFFIXES:
        text = extract_text_from_bytes(filename, data)
        return _build_cached_pdf(key, _plain_preview_html(f"{filename} · 文本内容预览", text))
    raise UnsupportedPreviewError(
        f"该文件格式（{suffix or '未知'}）暂不支持在线预览，请下载后查看"
    )


def render_preview_pdf_from_path(path: str | Path, filename: str | None = None) -> bytes:
    p = Path(path)
    name = filename or p.name
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise UnsupportedPreviewError(f"读取文件失败：{exc}") from exc
    return render_preview_pdf_from_bytes(data, name)
