"""收件箱通知解析、分类与自动化预处理。

真实接口 ``notice.chaoxing.com/pc/notice/getNoticeList`` 返回的通知条目（2026-10 实测）：

.. code-block:: json

   {
     "title": "作业结束提醒",
     "content": "课程名称：Linux操作系统\\r作业名称：20261020-实验五\\r...",
     "createrName": "学习通知",
     "completeTime": "2026-10-31 00:04:13",
     "isread": 1,
     "idCode": "...",
     "attachment": "[{\"attachmentType\":25,\"att_web\":{...examOrWorkId/examOrWork/title/courseId/url...}}]",
     "extendParam": {"cparams": "{\"funConfig\":{\"funTag\":3,...},\"rawType\":3,...}"}
   }

- ``att_web.examOrWork`` == "work"/"exam" -> 在线答题（``att_web.url`` 为进入答题的链接，已带 enc）
- ``att_subject`` -> 活动 / 随堂练习
- ``att_file`` / ``att_pic`` 等 -> 文件型作业（带附件）
"""
from __future__ import annotations

import json as _json
import re
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.models.schemas import (
    Assignment,
    Notice,
    NoticeAttachment,
    NoticeKind,
    Question,
)
from app.utils.logger import logger


def _s(*values: Any) -> str:
    for v in values:
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _nested(item: Any, *paths: str) -> Any:
    cur: Any = item
    for p in paths:
        if isinstance(cur, dict):
            cur = cur.get(p)
        else:
            return None
    return cur


def _parse_json(s: Any) -> Any:
    if isinstance(s, (list, dict)):
        return s
    if not s:
        return []
    try:
        return _json.loads(s)
    except Exception:  # noqa: BLE001
        return []


def _content_field(content: str, label: str) -> str:
    """从通知正文里提取「标签：值」（正文以 \\r 或 \\n 分行）。"""
    for line in re.split(r"[\r\n]+", content or ""):
        line = line.strip()
        if line.startswith(label):
            return line.split("：", 1)[-1].strip()
        if line.startswith(label.rstrip("：") + ":"):
            return line.split(":", 1)[-1].strip()
    return ""


def _parse_cparams(item: dict) -> dict:
    result = _parse_json(_nested(item, "extendParam", "cparams"))
    return result if isinstance(result, dict) else {}


def _format_ms(ms: Any) -> str:
    """把毫秒时间戳格式化为 YYYY-MM-DD HH:mm。"""
    if ms is None or ms == "":
        return ""
    try:
        from datetime import datetime

        return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M")
    except Exception:  # noqa: BLE001
        return ""


def parse_notice_item(item: dict) -> Notice:
    """把 getNoticeList 的原始条目解析为 :class:`Notice`。"""
    title = _s(item.get("title"))
    content = _s(item.get("content"))
    attachments = _parse_json(item.get("attachment"))
    cparams = _parse_cparams(item)

    kind = NoticeKind.OTHER
    type_name = "通知"
    url = ""
    course_name = ""
    work_id = ""
    file_attachments: list[NoticeAttachment] = []
    raw_type = _s(cparams.get("rawType"), _nested(cparams, "funConfig", "funTag"))

    for att in attachments:
        if not isinstance(att, dict):
            continue
        # 在线答题：作业/考试
        att_web = att.get("att_web") or {}
        if att_web.get("examOrWork") in ("work", "exam"):
            kind = NoticeKind.ONLINE
            type_name = "作业" if att_web.get("examOrWork") == "work" else "考试"
            url = _s(att_web.get("url"))
            title = _s(att_web.get("title")) or title
            course_name = _s(att_web.get("courseName"))
            work_id = _s(att_web.get("examOrWorkId"))
            break
        # 活动 / 随堂练习
        att_subject = att.get("att_subject") or {}
        if att_subject.get("subjectTitle"):
            if kind == NoticeKind.OTHER:
                type_name = "活动"
            url = url or _s(att_subject.get("subjectLink"))
            title = _s(att_subject.get("subjectTitle")) or title
            continue
        # 文件附件（文件型作业）
        f = att.get("att_file") or att.get("file") or att.get("att_pic") or att.get("pic")
        if isinstance(f, dict):
            file_attachments.append(
                NoticeAttachment(
                    name=_s(f.get("name"), f.get("fileName"), f.get("title")),
                    url=_s(f.get("url"), f.get("fileUrl"), f.get("downloadUrl"), f.get("src")),
                )
            )
            if kind == NoticeKind.OTHER:
                kind = NoticeKind.FILE
                type_name = "文件作业"
        elif isinstance(f, str) and f:
            file_attachments.append(NoticeAttachment(name=f, url=""))

    # 课程名兜底：cparams.courseName -> content「课程名称：」行
    if not course_name:
        course_name = _s(_nested(cparams, "funConfig", "content", "courseName"))
    if not course_name:
        course_name = _content_field(content, "课程名称")

    # 作业创建/发布时间：优先 cparams 的 startTime，其次通知 insertTime
    publish_time = _format_ms(_nested(cparams, "funConfig", "content", "startTime"))
    if not publish_time:
        publish_time = _format_ms(item.get("insertTime"))

    # 正文含「作业名称」但无 att_web 时，仍标记为作业（但缺少答题链接，无法自动作答）
    if kind == NoticeKind.OTHER and _content_field(content, "作业名称"):
        type_name = "作业"

    return Notice(
        notice_id=_s(item.get("idCode"), item.get("uuid"), item.get("id")),
        kind=kind,
        raw_type=raw_type,
        type_name=type_name,
        title=title,
        content=content,
        creator=_s(item.get("createrName"), item.get("creatorName"), item.get("creator")),
        course_name=course_name,
        complete_time=_s(item.get("completeTime"), item.get("sendTime")),
        is_read=bool(item.get("isread", item.get("isRead", 0))),
        url=url,
        work_id=work_id,
        publish_time=publish_time,
        attachments=file_attachments,
    )


# ---- 附件下载与文本抽取 ----

async def download_attachment(attachment: NoticeAttachment, session_cookies: list[dict]) -> Path | None:
    """下载附件到数据目录，返回本地路径。"""
    if not attachment.url:
        return None
    settings = get_settings()
    out_dir = Path(settings.data_dir) / "attachments"
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", attachment.name or "attachment")
    dest = out_dir / filename

    import httpx

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    try:
        async with httpx.AsyncClient(follow_redirects=True, headers=headers, timeout=60.0) as client:
            for c in session_cookies:
                try:
                    client.cookies.set(c["name"], c["value"], domain=c.get("domain"))
                except Exception:  # noqa: BLE001
                    continue
            url = attachment.url
            if url.startswith("/"):
                url = f"https://notice.chaoxing.com{url}"
            resp = await client.get(url)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
        return dest
    except Exception as exc:  # noqa: BLE001
        logger.warning("附件下载失败 {}：{}", attachment.name, exc)
        return None


def _docx_to_text(document) -> str:
    """抽取 docx 全部文本：正文段落 + 表格（按文档顺序）。

    实验报告类模板的关键内容（实验目的/过程/总结）都在表格里，
    必须同时抽取表格文本，否则 AI 拿不到要求会乱答。
    """
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn

    blocks: list[str] = []
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            blocks.append(Paragraph(child, document).text)
        elif child.tag == qn("w:tbl"):
            table = Table(child, document)
            for row in table.rows:
                cells: list[str] = []
                seen: set[int] = set()
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    cells.append(cell.text.strip())
                blocks.append(" | ".join(c for c in cells if c))
    return "\n".join(b for b in blocks if b.strip())


def extract_file_text(path: Path) -> str:
    """尽力抽取附件文本；PDF/DOCX 依赖可选库，未安装时返回占位说明。"""
    suffix = path.suffix.lower()
    try:
        if suffix in (".txt", ".md", ".markdown", ".csv", ".json"):
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".docx":
            try:
                import docx  # 可选依赖 python-docx

                d = docx.Document(str(path))
                return _docx_to_text(d)
            except ImportError:
                return f"[附件 {path.name} 为 docx，需安装 python-docx 以抽取文本]"
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader  # 可选依赖 pypdf

                reader = PdfReader(str(path))
                return "\n".join(page.extract_text() or "" for page in reader.pages)
            except ImportError:
                return f"[附件 {path.name} 为 pdf，需安装 pypdf 以抽取文本]"
        if suffix in (".xlsx", ".pptx"):
            return _extract_ooxml_text(suffix, path.read_bytes())
        return f"[附件 {path.name}（{suffix or '未知'} 格式）无法自动抽取文本，请人工查看]"
    except Exception as exc:  # noqa: BLE001
        return f"[附件 {path.name} 文本抽取失败：{exc}]"


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """从附件字节内容直接抽取文本（docx / pdf / txt 等），避免落盘。

    文件型作业的核心：下载附件后抽取实验指导书文本，交给 AI 按附件要求作答。
    docx 会同时抽取正文与表格文本（实验报告要求通常都在表格里）。
    """
    suffix = Path(filename).suffix.lower() if filename else ""
    try:
        if suffix in (".txt", ".md", ".markdown", ".csv", ".json"):
            return content.decode("utf-8", errors="ignore")
        if suffix == ".docx":
            import io

            import docx  # python-docx

            d = docx.Document(io.BytesIO(content))
            return _docx_to_text(d)
        if suffix == ".pdf":
            import io

            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(content))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        if suffix in (".xlsx", ".pptx"):
            return _extract_ooxml_text(suffix, content)
        return f"[附件 {filename}（{suffix or '未知'} 格式）无法自动抽取文本，请人工查看]"
    except Exception as exc:  # noqa: BLE001
        return f"[附件 {filename} 文本抽取失败：{exc}]"


def _extract_ooxml_text(suffix: str, content: bytes) -> str:
    """用标准库 zip+xml 抽取 xlsx / pptx 中的文字（不依赖 openpyxl/python-pptx）。"""
    import io
    import zipfile
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = zf.namelist()

        def local(tag: str) -> str:
            return tag.rsplit("}", 1)[-1]

        if suffix == ".pptx":
            slide_names = sorted(
                [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1)),
            )
            parts: list[str] = []
            for idx, name in enumerate(slide_names, 1):
                root = ET.fromstring(zf.read(name))
                texts: list[str] = []
                for p in root.iter():
                    if local(p.tag) == "p":
                        buf = [t.text or "" for t in p.iter() if local(t.tag) == "t"]
                        if any(x.strip() for x in buf):
                            texts.append("".join(buf))
                if texts:
                    parts.append(f"【幻灯片 {idx}】\n" + "\n".join(texts))
            return "\n\n".join(parts)

        # xlsx
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if local(si.tag) == "si":
                    shared.append("".join(t.text or "" for t in si.iter() if local(t.tag) == "t"))
        parts = []
        sheet_names = sorted(
            [n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
        )
        for sheet in sheet_names:
            root = ET.fromstring(zf.read(sheet))
            lines: list[str] = []
            for row in root.iter():
                if local(row.tag) != "row":
                    continue
                cells: list[str] = []
                for cell in row:
                    if local(cell.tag) != "c":
                        continue
                    ctype = cell.attrib.get("t", "")
                    val = ""
                    for child in cell:
                        if local(child.tag) == "v":
                            val = child.text or ""
                            break
                        if local(child.tag) == "is":
                            val = "".join(t.text or "" for t in child.iter() if local(t.tag) == "t")
                            break
                    if ctype == "s" and val.isdigit():
                        idx = int(val)
                        val = shared[idx] if 0 <= idx < len(shared) else val
                    if val:
                        cells.append(val)
                if cells:
                    lines.append(" | ".join(cells))
            if lines:
                parts.append("\n".join(lines))
        return "\n\n".join(parts)


def notice_to_assignment(notice: Notice, requirements_text: str) -> Assignment:
    """把文件型/在线答题通知转换为 AI 代做引擎可消费的 Assignment。"""
    req = (requirements_text or notice.content or notice.title).strip()[:6000]
    question = Question(
        index=1,
        qtype="short",
        title=req or notice.title,
    )
    return Assignment(
        assignment_id=f"notice_{notice.notice_id}",
        course_id="",
        course_name=notice.course_name or "收件箱",
        title=notice.title,
        status="未提交",
        url=notice.url,
        questions=[question],
    )
