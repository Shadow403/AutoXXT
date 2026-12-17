"""学习通 doWork 提交页解析与表单构造（纯函数，便于测试）。

真实页面结构（2026-12 实测）：
- 表单 `#submitForm` action 为 `/mooc-ans/work/addStudentWorkNewWeb?...`（POST）
- 隐藏字段包含 courseId/classId/cpi/workRelationId/workAnswerId/enc_work/token 等
- 每题一个 `.questionLi`，id=`question{qid}`，隐藏字段 `answertype{qid}`
- 简答/报告类（type 4 等）的 UEditor 提交字段名为 `answer{qid}`
- 附件通过 UEditor 的 `/upload-ans/ueditorupload/attachment` 上传后，
  将返回的 objectId 插入 `insertCloud.html` iframe HTML 到答案中。
"""
from __future__ import annotations

import base64
import html as html_lib
import json
import re
from typing import Any
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit


UPLOAD_DOMAIN = "https://mooc1-api.chaoxing.com/upload-ans"


def _parse_attrs(tag: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    body = re.sub(r"^<\s*[\w:-]+", "", tag, flags=re.S)
    body = re.sub(r"/?>$", "", body, flags=re.S)
    for m in re.finditer(
        r"([\w:-]+)\s*(?:=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+)))?",
        body,
    ):
        key = m.group(1).lower()
        value = m.group(2)
        if value is None:
            value = m.group(3)
        if value is None:
            value = m.group(4)
        attrs[key] = html_lib.unescape(value if value is not None else "")
    return attrs


def extract_input_values(page_html: str) -> dict[str, str]:
    """提取页面中所有带 id 的 input 的 value（含没有 name 的辅助字段）。"""
    out: dict[str, str] = {}
    for m in re.finditer(r"<input\b[^>]*>", page_html, re.I | re.S):
        a = _parse_attrs(m.group(0))
        if a.get("id"):
            out[a["id"]] = a.get("value", "")
    return out


_QTYPE_BY_NAME = {
    "单选题": "single",
    "多选题": "multi",
    "判断题": "judge",
    "填空题": "fill",
    "简答题": "short",
    "论述题": "short",
    "问答题": "short",
    "报告": "short",
}


def parse_work_page(page_html: str) -> dict[str, Any]:
    """解析 doWork 页：表单 action、隐藏字段、题目 qid/题型、上传配置。"""
    form_match = re.search(
        r"<form\b[^>]*id=[\"']submitForm[\"'][^>]*>(.*?)</form>",
        page_html,
        re.I | re.S,
    )
    if not form_match:
        # 属性顺序可能不同，放宽再找一次
        form_match = re.search(
            r"<form\b[^>]*id=[\"']submitForm[\"'][^>]*>",
            page_html,
            re.I | re.S,
        )
        if not form_match:
            raise ValueError("未找到学习通作业提交表单 submitForm")
        form_tag = form_match.group(0)
        form_body = page_html[form_match.end():]
        end = form_body.find("</form>")
        form_body = form_body[:end] if end >= 0 else form_body
    else:
        # group(1) 是表单内部；重新取完整开始标签
        start = page_html.rfind("<form", 0, form_match.start(1))
        form_tag = page_html[start:form_match.start(1)]
        form_body = form_match.group(1)

    fa = _parse_attrs(form_tag)
    action = fa.get("action", "")
    if not action:
        raise ValueError("提交表单缺少 action")
    method = (fa.get("method") or "post").upper()

    base_data: dict[str, str] = {}
    for m in re.finditer(r"<input\b[^>]*>", form_body, re.I | re.S):
        a = _parse_attrs(m.group(0))
        name = a.get("name", "")
        if not name:
            continue
        itype = (a.get("type") or "text").lower()
        if itype in {"file", "submit", "button", "reset", "image", "radio", "checkbox"}:
            continue
        base_data[name] = a.get("value", "")

    # 题目元数据：顺序与 _parse_questions 一致
    questions: list[dict[str, Any]] = []
    for m in re.finditer(r"<div\b[^>]*class=[\"'][^\"']*questionLi[^\"']*[\"'][^>]*>", page_html, re.I | re.S):
        a = _parse_attrs(m.group(0))
        qid = ""
        id_match = re.search(r"question(\d+)", a.get("id", ""))
        if id_match:
            qid = id_match.group(1)
        if not qid:
            qid = a.get("data", "")
        if not qid:
            continue
        type_code = ""
        tm = re.search(
            r"<input\b[^>]*id=[\"']answertype" + re.escape(qid) + r"[\"'][^>]*>",
            page_html,
            re.I | re.S,
        )
        if tm:
            type_code = _parse_attrs(tm.group(0)).get("value", "")
        type_name = a.get("typename", "")
        questions.append(
            {
                "qid": qid,
                "type_code": type_code,
                "type_name": type_name,
                "qtype": _QTYPE_BY_NAME.get(type_name, ""),
                "index": len(questions) + 1,
            }
        )

    inputs = extract_input_values(page_html)
    upload = {
        "url": f"{UPLOAD_DOMAIN}/ueditorupload/attachment?uploadtype=work",
        "enc": inputs.get("uploadEnc") or "",
        "time": inputs.get("uploadTimeStamp") or "",
        "uid": inputs.get("userId") or "",
    }
    return {
        "action": action,
        "method": method,
        "base_data": base_data,
        "questions": questions,
        "inputs": inputs,
        "upload": upload,
    }


def _parse_work_window_time(raw: str, now):
    from datetime import datetime

    s = str(raw or "").strip().replace("：", ":").replace("/", "-")
    s = re.sub(r"\s+", " ", s)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        return dt
    try:
        return datetime.strptime(f"{now.year}-{s}", "%Y-%m-%d %H:%M")
    except ValueError:
        pass
    return None


def _work_page_text(page_html: str) -> str:
    text = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", page_html or "", flags=re.I | re.S)
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def _extract_work_window(page_html: str, current):
    text = _work_page_text(page_html)
    m = re.search(
        r"作答时间\s*[:：]?\s*"
        r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}|\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})"
        r"\s*至\s*"
        r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}|\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})",
        text,
    )
    if m:
        start = _parse_work_window_time(m.group(1), current)
        end = _parse_work_window_time(m.group(2), current)
        return start, end
    # 考试/部分作业页使用「开始时间：YYYY-... 结束时间：YYYY-...」格式
    ms = re.search(
        r"开始时间\s*[:：]\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})", text
    )
    me = re.search(
        r"结束时间\s*[:：]\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})", text
    )
    if ms or me:
        start = _parse_work_window_time(ms.group(1), current) if ms else None
        end = _parse_work_window_time(me.group(1), current) if me else None
        return start, end
    return None, None


def parse_work_window(page_html: str, now=None) -> dict[str, str]:
    """读取作业页里的作答时间窗口，返回 YYYY-MM-DD HH:MM 格式的开始/结束时间。"""
    from datetime import datetime

    current = now or datetime.now()
    start, end = _extract_work_window(page_html, current)
    out: dict[str, str] = {}
    if start is not None:
        out["start"] = start.strftime("%Y-%m-%d %H:%M")
    if end is not None:
        out["end"] = end.strftime("%Y-%m-%d %H:%M")
    return out


def describe_unavailable_work_page(page_html: str, now=None) -> str:
    """解释为什么提交页没有 submitForm：优先识别作答时间已截止/尚未开始。"""
    from datetime import datetime

    current = now or datetime.now()
    text = _work_page_text(page_html)
    start, end = _extract_work_window(page_html, current)
    if end and current > end:
        return f"作业已超过截止时间（截止时间：{end.strftime('%Y-%m-%d %H:%M')}），无法提交"
    if start and current < start:
        return f"作业尚未开始作答（开始时间：{start.strftime('%Y-%m-%d %H:%M')}），暂不可提交"
    if any(word in text for word in ("已过截止时间", "已截止", "已结束", "超出作答时间")):
        return "作业已截止，无法提交"
    if any(word in text for word in ("尚未开始", "未开始作答", "作答时间未到")):
        return "作业尚未开始作答，暂不可提交"
    if "查看详情" in text or "作业详情" in text:
        return "该作业当前无法提交（学习通返回了作业详情页，可能已过截止时间或尚未开始）"
    return ""


def build_submit_url(action: str, page_url: str, py_flag: str = "") -> str:
    """按页面 JS version()/saveAnswer() 规则补全提交 URL 的查询参数。"""
    absolute = urljoin(page_url, action)
    parts = urlsplit(absolute)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["pyFlag"] = py_flag
    query["ua"] = "pc"
    query["formType"] = "post"
    query["saveStatus"] = "1"
    version = str(int(query.get("version", "0") or "0") + 1) if "version" in query else "1"
    query["version"] = version
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def text_to_editor_html(text: str) -> str:
    """把纯文本作答转为 UEditor 可接受的 HTML 段落。"""
    content = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [p for p in re.split(r"\n\s*\n+", content) if p.strip()]
    if not paragraphs:
        paragraphs = [content]
    blocks: list[str] = []
    for para in paragraphs:
        lines = [ln.strip() for ln in para.split("\n")]
        rendered_lines: list[str] = []
        for line in lines:
            if not line:
                continue
            # 去掉 Markdown 标题/粗体标记，避免把 # ** 原样显示在编辑器里
            plain = re.sub(r"^#{1,6}\s*", "", line)
            plain = re.sub(r"\*\*(.*?)\*\*", r"\1", plain)
            rendered_lines.append(html_lib.escape(plain, quote=False))
        if rendered_lines:
            blocks.append("<p>" + "<br>".join(rendered_lines) + "</p>")
    return "".join(blocks)


def answer_to_form_value(meta: dict[str, Any], answer: str) -> str:
    """按学习通题型编码一个题目的作答值。"""
    type_code = str(meta.get("type_code") or "")
    qtype = str(meta.get("qtype") or "")
    text = str(answer or "")
    # 判断题：学习通页面选项 span 的 data 值是 true / false（正确 / 错误），不是 A / B。
    if qtype == "judge" or type_code == "3":
        t = text.strip()
        t_lower = t.lower()
        if t_lower in {"true", "t", "1", "正确", "对", "是", "√", "a", "a对选择", "a对"}:
            return "true"
        if t_lower in {"false", "f", "0", "错误", "错", "否", "×", "b", "b错选择", "b错"}:
            return "false"
        if "正确" in t or t == "对":
            return "true"
        if "错误" in t or "错" in t:
            return "false"
        return t
    if qtype in {"single", "multi"} or type_code in {"0", "1"}:
        letters = re.findall(r"(?<![A-Za-z])([A-Z])(?![A-Za-z])", text)
        if qtype == "single":
            return letters[0] if letters else text.strip()[:1]
        if qtype == "multi":
            return ",".join(dict.fromkeys(letters)) if letters else text.strip()
        # type_code 能识别题型但 qtype 缺失时的兜底
        if type_code == "0":
            return letters[0] if letters else text.strip()[:1]
        if type_code == "1":
            return ",".join(dict.fromkeys(letters)) if letters else text.strip()
    return text_to_editor_html(text)


def _encode_attach_name(obj: dict[str, Any]) -> str:
    """模拟 JS: btoa(encodeURIComponent(JSON.stringify(obj)))。"""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    encoded = quote(raw, safe="!~*'()-._")
    return base64.b64encode(encoded.encode("ascii")).decode("ascii")


def _file_ext(filename: str) -> str:
    clean = str(filename or "").strip()
    if "." in clean:
        return clean.rsplit(".", 1)[-1].lower()
    return ""


def build_attachment_iframe_html(
    upload_response: dict[str, Any],
    fallback_filename: str = "",
    fallback_format: str = "",
) -> str:
    """按学习通 UEditor uploadCommon.js 的逻辑拼出附件块 HTML。"""
    if not isinstance(upload_response, dict) or upload_response.get("state") != "SUCCESS":
        raise ValueError(f"附件上传失败：{upload_response}")
    url = str(upload_response.get("url") or "")
    qs = parse_qs(urlsplit(url).query)
    obj_id = (qs.get("objectId") or qs.get("objectid") or [""])[0]
    if not obj_id:
        m = re.search(r"objectId=([^&]+)", url)
        if m:
            obj_id = m.group(1)
    if not obj_id:
        raise ValueError("附件上传返回中没有 objectId")
    file_name = str(upload_response.get("original") or fallback_filename or "attachment")
    file_type = str(upload_response.get("fileType") or fallback_format or _file_ext(file_name))
    file_type = file_type.lstrip(".").lower() or "file"
    size = int(upload_response.get("size") or 0)
    name_b64 = _encode_attach_name(
        {"objectid": obj_id, "name": file_name, "type": file_type, "size": size}
    )
    esc = lambda v: html_lib.escape(str(v), quote=True)  # noqa: E731
    return (
        '<p><br></p><div class="editor-iframe" contenteditable="false">'
        '<iframe frameborder="0" scrolling="no" '
        'src="/ananas/common-modules/attachment/insertCloud.html" '
        'class="attach-iframe" module="insertAttach" '
        f'objectid="{esc(obj_id)}" filename="{esc(file_name)}" filetype="{esc(file_type)}" '
        f'filesize="{size}" name="{esc(name_b64)}" '
        'style="display: block; max-width: 620px; width: 100%; height: 74px;"></iframe>'
        "</div><p><br></p>"
    )


def build_form_data(
    parsed: dict[str, Any],
    answers: dict[int, str],
    uploaded_attachments: list[dict[str, Any]] | None = None,
    *,
    py_flag: str = "",
    attach_question_index: int = 1,
) -> dict[str, str]:
    """组合最终提交表单字段。

    uploaded_attachments 为 `build_attachment_iframe_html` 返回的 HTML 片段列表。
    """
    data = dict(parsed.get("base_data", {}))
    questions = parsed.get("questions", [])
    qid_list = [str(q.get("qid")) for q in questions]
    data["answerwqbid"] = "".join(f"{qid}," for qid in qid_list)
    data["pyFlag"] = py_flag
    attachment_html = "".join(uploaded_attachments or [])
    for i, q in enumerate(questions, 1):
        qid = str(q.get("qid"))
        answer_value = answer_to_form_value(q, answers.get(i, ""))
        if attachment_html and i == attach_question_index:
            answer_value += attachment_html
        data[f"answer{qid}"] = answer_value
    return data
