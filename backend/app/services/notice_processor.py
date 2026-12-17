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
    is_exam = False
    exam_start_time = ""
    exam_end_time = ""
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
            is_exam = att_web.get("examOrWork") == "exam"
            type_name = "考试" if is_exam else "作业"
            url = _s(att_web.get("url"))
            title = _s(att_web.get("title")) or title
            course_name = _s(att_web.get("courseName"))
            work_id = _s(att_web.get("examOrWorkId"))
            if is_exam:
                exam_start_time = _normalize_exam_time(
                    _s(att_web.get("startTime"), att_web.get("examStartTime"), att_web.get("start_time"), att_web.get("beginTime"))
                )
                exam_end_time = _normalize_exam_time(
                    _s(att_web.get("endTime"), att_web.get("examEndTime"), att_web.get("end_time"), att_web.get("finishTime"))
                )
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
        is_exam=is_exam,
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
        exam_start_time=exam_start_time,
        exam_end_time=exam_end_time,
    )


def _normalize_exam_time(value: Any) -> str:
    """把考试时间字段统一为可读字符串（毫秒时间戳或原始时间文本）。"""
    s = str(value or "").strip()
    if not s:
        return ""
    if s.isdigit():
        return _format_ms(s)
    return s.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")


_EXAM_DT = r"\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}(?:\s*日)?(?:[ \t]+\d{1,2}[:：]\d{2})?"


def _parse_datetime_value(value: Any):
    """解析考试时间文本/时间戳，失败返回 None。"""
    from datetime import datetime

    if value is None or value == "":
        return None
    s = str(value).strip()
    if s.isdigit():
        try:
            num = int(s)
            if num > 10**12:
                num /= 1000
            return datetime.fromtimestamp(num)
        except Exception:  # noqa: BLE001
            return None
    s = s.replace("年", "-").replace("月", "-").replace("日", " ").replace("/", "-")
    s = re.sub(r"[:：]", ":", s)
    s = re.sub(r"\s+", " ", s).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        try:
            return datetime(
                int(m.group(1)), int(m.group(2)), int(m.group(3)),
                int(m.group(4) or 0), int(m.group(5) or 0),
            )
        except ValueError:
            return None
    return None


def _parse_exam_end(value: Any):
    dt = _parse_datetime_value(value)
    if dt is not None and not re.search(r"[:：]\s*\d{1,2}", str(value or "")):
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt


def _extract_exam_window_from_content(text: str):
    """从考试通知正文/标题中提取开始、结束时间（找不到返回 None）。"""
    start = end = None
    base = str(text or "")
    m = re.search(r"(?:考试|作答|答题)?开始时间\s*[:：]\s*(" + _EXAM_DT + r")", base)
    if m:
        start = _parse_datetime_value(m.group(1))
    m = re.search(r"(?:考试|作答|答题)?结束时间\s*[:：]\s*(" + _EXAM_DT + r")", base)
    if not m:
        m = re.search(r"截止时间\s*[:：]\s*(" + _EXAM_DT + r")", base)
    if m:
        end = _parse_exam_end(m.group(1))
    if not start:
        m = re.search(
            r"考试时间\s*[:：]\s*(" + _EXAM_DT + r")\s*(?:-|~|—|至|到)\s*(" + _EXAM_DT + r")",
            base,
        )
        if m:
            start = _parse_datetime_value(m.group(1))
            end = _parse_exam_end(m.group(2))
        else:
            m = re.search(r"考试时间\s*[:：]\s*(" + _EXAM_DT + r")", base)
            if m:
                start = _parse_datetime_value(m.group(1))
    return start, end


_MOBILE_ONLY_RE = re.compile(
    r"仅支持.{0,6}手机|仅限.{0,6}手机|只能.{0,4}手机|只能用.{0,4}手机|仅可使用.{0,4}手机"
    r"|手机(?:端|APP)?作答|移动端作答|请使用.{0,8}手机|学习通\s*APP.{0,8}作答|客户端作答"
)
_EXAM_NOT_STARTED_RE = re.compile(
    r"尚未开始|还未开始|未开始作答|(?:考试|作答|答题)?时间未到|未到(?:考试|作答|答题)?时间|还未到.{0,8}(?:时间|开始)|考试.{0,6}未开始"
)
_EXAM_ENDED_RE = re.compile(r"考试已结束|已结束考试|已截止|已过期|超出.{0,8}作答时间")


def classify_exam_notice(notice: Notice, now=None) -> tuple[str, str]:
    """判断考试是否可在电脑端开始作答，并返回 (状态, 提示文案)。

    状态：
    - ready：时间已到且电脑端链接可用，可开始作答
    - not_started：作答时间未到 / 尚未开始
    - mobile_only：只能使用手机端 / 移动端作答
    - ended：考试已结束或已截止
    - unavailable：缺少电脑端可打开链接或其他原因无法开始
    """
    from datetime import datetime

    current = now or datetime.now()
    text = f"{notice.title or ''}\n{notice.content or ''}"
    url = str(notice.url or "").strip()
    if _MOBILE_ONLY_RE.search(text) or "mobilelearn.chaoxing.com" in url.lower():
        return "mobile_only", "该考试仅支持在手机端作答，请使用学习通手机端打开"

    start = _parse_datetime_value(notice.exam_start_time) if notice.exam_start_time else None
    end = _parse_exam_end(notice.exam_end_time) if notice.exam_end_time else None
    c_start, c_end = _extract_exam_window_from_content(text)
    start = start or c_start
    end = end or c_end
    start_text = start.strftime("%Y-%m-%d %H:%M") if start else ""
    end_text = end.strftime("%Y-%m-%d %H:%M") if end else ""

    if _EXAM_ENDED_RE.search(text) or (end is not None and current > end):
        return "ended", "考试已结束" + (f"（结束时间：{end_text}）" if end_text else "")
    if _EXAM_NOT_STARTED_RE.search(text) or (start is not None and current < start):
        return (
            "not_started",
            "考试尚未开始"
            + (f"，开始时间：{start_text}" if start_text else "")
            + "，请到时间后再进入作答",
        )
    if not url or not re.match(r"^(https?://|mock://)", url, re.IGNORECASE):
        return "unavailable", "该考试暂不支持在电脑端打开，请前往学习通查看或使用手机端作答"
    return "ready", "考试已开始，可在电脑端打开作答" + (f"（结束时间：{end_text}）" if end_text else "")


def _norm_text(value: Any) -> str:
    return re.sub(r"[\s《》<>\[\]【】()（）]+", "", str(value or "")).lower()


def _a_get(assignment: Any, key: str) -> str:
    if isinstance(assignment, dict):
        return str(assignment.get(key) or "")
    return str(getattr(assignment, key, "") or "")


def enrich_notice(notice: Notice, assignments: list[Any], now=None) -> Notice:
    """为收件箱通知补充「对应作业列表状态」或「考试可作答性提示」。"""
    if notice.is_exam or notice.type_name == "考试":
        notice.is_exam = True
        notice.exam_state, notice.exam_message = classify_exam_notice(notice, now)
        return notice

    is_homework = (
        notice.type_name in ("作业", "文件作业")
        or notice.kind in (NoticeKind.FILE, NoticeKind.ONLINE)
    )
    if not is_homework:
        return notice

    match = None
    if notice.work_id:
        match = next(
            (a for a in assignments if str(_a_get(a, "assignment_id")) == str(notice.work_id)),
            None,
        )
    if match is None:
        nc = _norm_text(notice.course_name)
        titles = {_norm_text(notice.title)}
        content_title = _norm_text(_content_field(notice.content, "作业名称"))
        if content_title:
            titles.add(content_title)
        titles.discard("")
        if titles:
            candidates = [
                a
                for a in assignments
                if _norm_text(_a_get(a, "title")) in titles
                and (not nc or _norm_text(_a_get(a, "course_name")) == nc)
            ]
            if len(candidates) == 1:
                match = candidates[0]
    if match is not None:
        notice.assignment_id = _a_get(match, "assignment_id")
        notice.assignment_status = _a_get(match, "status")
        notice.assignment_deadline = _a_get(match, "deadline")
    return notice


def enrich_notices(notices: list[Notice], assignments: list[Any], now=None) -> list[Notice]:
    return [enrich_notice(n, assignments, now) for n in notices]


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
