"""解析学习通作业「查看详情」页：总成绩、教师评语、每题批阅情况与审批进度。"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from lxml import html as lxml_html


def _text(element: Any, *, preserve_lines: bool = False) -> str:
    if element is None:
        return ""
    raw = "".join(element.itertext()).replace("\xa0", " ").replace("\u3000", " ")
    if preserve_lines:
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line).strip()
    return re.sub(r"\s+", " ", raw).strip()


def _first_text(root: Any, xpath: str, *, preserve_lines: bool = False) -> str:
    for element in root.xpath(xpath):
        value = _text(element, preserve_lines=preserve_lines)
        if value:
            return value
    return ""


def _parse_number(value: Any) -> float | None:
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _format_score(value: float | None) -> str:
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        value = value.strip()
        if value and value not in out:
            out.append(value)
    return out


def _normalize_answer(answer: str) -> str:
    text = re.sub(r"\s+", "", str(answer or "")).upper().strip(";；")
    if re.fullmatch(r"[A-Z]+", text):
        return "".join(sorted(text))
    return text


def _judge_question(
    score: float | None, user_answer: str, correct_answer: str, qtype: str = ""
) -> tuple[str, str]:
    if score is None:
        return "ungraded", "待批阅"
    objective = any(
        key in str(qtype or "") for key in ("单选", "多选", "判断", "填空")
    )
    user = _normalize_answer(user_answer)
    correct = _normalize_answer(correct_answer)
    if objective and user and correct:
        if user == correct:
            return "correct", "正确"
        if score > 0:
            return "partial", "部分得分"
        return "wrong", "错误"
    if objective and correct and not user:
        return "wrong", "错误"
    if score > 0 or not objective:
        return "graded", "已评分"
    return "wrong", "错误"


def parse_work_grade_page(
    page_html: str, page_url: str = "", status_hint: str = ""
) -> dict[str, Any]:
    """解析学习通作业详情页；非「查看详情」页面表示未查到已提交记录。"""
    empty_summary = {"correct": 0, "wrong": 0, "partial": 0, "graded": 0, "ungraded": 0}
    try:
        tree = lxml_html.fromstring(page_html or "<html></html>")
    except Exception:  # noqa: BLE001
        tree = lxml_html.fromstring("<html></html>")
    path = urlsplit(str(page_url or "")).path.lower()
    has_marking = bool(
        tree.xpath(
            "//*[contains(@class,'mark_table') or contains(@class,'fanyaMarking') "
            "or contains(@class,'questionLi')]"
        )
    )
    if any(token in path for token in ("/work/dowork", "/work/preview", "/work/prompt")) or (
        "/work/view" not in path and not has_marking
    ):
        return {
            "available": False,
            "submitted": False,
            "reviewed": False,
            "status": "not_submitted",
            "status_label": "未提交",
            "assignment_status": status_hint or "未提交",
            "title": _first_text(tree, "//*[contains(@class,'mark_title')]"),
            "total_score": None,
            "full_score": None,
            "score_text": "",
            "teacher_comment": "",
            "total_questions": 0,
            "questions": [],
            "summary": dict(empty_summary),
            "progress": [],
            "message": "未查询到该作业的已提交记录，可能尚未提交或暂不可查看。",
        }

    title = _first_text(tree, "//*[contains(@class,'mark_title')]")
    head_text = _first_text(tree, "//*[contains(@class,'detailsHead')]")
    if not title:
        title = _first_text(tree, "//title")
    full_score: float | None = None
    match = re.search(r"满分\s*[:：]?\s*(\d+(?:\.\d+)?)", head_text)
    if match:
        full_score = float(match.group(1))

    total_el = tree.xpath("//*[contains(@class,'resultNum')]")
    total_text = _text(total_el[0]) if total_el else ""
    total_score = _parse_number(total_text) if total_text else None

    teacher_comment = ""
    for heading in tree.xpath(
        "//*[self::h2 or self::h3 or self::div]"
        "[contains(normalize-space(.),'作业批语') or contains(normalize-space(.),'教师评语') "
        "or contains(normalize-space(.),'批语')]"
    ):
        # 只处理最内层标题，避免把整页容器当作批语
        if any(
            isinstance(child.tag, str)
            and ("作业批语" in _text(child) or "教师评语" in _text(child) or "批语" in _text(child))
            for child in heading
        ):
            continue
        boxes = heading.xpath("ancestor::*[contains(@class,'borderBox')][1]")
        if boxes:
            pcon = boxes[0].xpath(".//*[contains(@class,'pcon')]")
            if pcon:
                teacher_comment = _text(pcon[0], preserve_lines=True)
                if teacher_comment:
                    break
        parent = heading.getparent()
        if parent is not None:
            candidate = _text(parent, preserve_lines=True)
            candidate = re.sub(r"^.*?批语\s*[:：]?\s*", "", candidate, count=1).strip()
            if candidate:
                teacher_comment = candidate
                break

    questions: list[dict[str, Any]] = []
    question_els = tree.xpath(
        "//*[contains(concat(' ',normalize-space(@class),' '),' questionLi ')]"
    )
    if not question_els:
        question_els = tree.xpath("//*[contains(@class,'questionLi')]")
    for position, qel in enumerate(question_els, start=1):
        name_text = _first_text(
            qel, ".//*[contains(@class,'mark_name')]"
        )
        index = position
        qtype = ""
        qtitle = name_text
        header_match = re.match(
            r"\s*(\d+)\s*[\.、]\s*[\(（]\s*([^\)）]+?)\s*[\)）]\s*(.*)",
            name_text,
            re.S,
        )
        if header_match:
            index = int(header_match.group(1))
            qtype = header_match.group(2).strip()
            qtitle = header_match.group(3).strip()
        elif not qtitle:
            qtitle = re.sub(r"^\s*\d+\s*[\.、]\s*", "", _text(qel))[:300]

        options = [
            _text(li)
            for li in qel.xpath(".//ul[contains(@class,'mark_letter')]//li")
            if _text(li)
        ]
        user_parts = [
            _text(node, preserve_lines=True)
            for node in qel.xpath(".//*[contains(@class,'stuAnswerContent')]")
        ]
        correct_parts = [
            _text(node, preserve_lines=True)
            for node in qel.xpath(".//*[contains(@class,'rightAnswerContent')]")
        ]
        user_answer = "\n".join(_dedupe(user_parts))
        correct_answer = "\n".join(_dedupe(correct_parts))

        score_nodes = qel.xpath(".//*[contains(@class,'totalScore')]")
        score: float | None = None
        score_text = ""
        for node in score_nodes:
            text = _text(node)
            if text:
                score = _parse_number(text)
                score_text = text
                break

        analysis_parts = [
            _text(node, preserve_lines=True)
            for node in qel.xpath(".//*[contains(@class,'qtAnalysis')]")
        ]
        analysis = "\n".join(_dedupe(analysis_parts))

        questions.append(
            {
                "index": index,
                "qtype": qtype,
                "title": qtitle,
                "options": options,
                "user_answer": user_answer,
                "correct_answer": correct_answer,
                "score": score,
                "score_text": score_text,
                "analysis": analysis,
            }
        )

    # 单题手动评分报告：平台未把总分拆到题目上时，用总成绩展示该题得分
    if (
        total_score is not None
        and total_score > 0
        and len(questions) == 1
        and (questions[0]["score"] is None or questions[0]["score"] == 0)
    ):
        questions[0]["score"] = total_score
        questions[0]["score_text"] = f"{_format_score(total_score)}分"

    summary = {"correct": 0, "wrong": 0, "partial": 0, "graded": 0, "ungraded": 0}
    for q in questions:
        judge, label = _judge_question(
            q["score"], q["user_answer"], q["correct_answer"], q.get("qtype", "")
        )
        q["judge"] = judge
        q["judge_label"] = label
        summary[judge] = summary.get(judge, 0) + 1

    reviewed = total_score is not None
    assignment_status = "已完成" if reviewed else "待批阅"
    if reviewed:
        progress = [
            {
                "key": "submitted",
                "label": "作业已提交",
                "state": "done",
                "description": "已成功提交到学习通",
            },
            {
                "key": "review",
                "label": "教师批阅",
                "state": "done",
                "description": "教师已完成批阅",
            },
            {
                "key": "published",
                "label": "成绩公布",
                "state": "done",
                "description": "可查看总成绩与每题批阅情况",
            },
        ]
        message = "教师已完成批阅，可查看总成绩与每题批阅情况。"
    else:
        progress = [
            {
                "key": "submitted",
                "label": "作业已提交",
                "state": "done",
                "description": "已成功提交到学习通",
            },
            {
                "key": "review",
                "label": "等待教师批阅",
                "state": "active",
                "description": "当前状态：待批阅，教师尚未完成批阅",
            },
            {
                "key": "published",
                "label": "成绩公布",
                "state": "pending",
                "description": "批阅完成后公布总成绩与每题得分",
            },
        ]
        message = "作业已提交，当前处于待批阅状态。"

    return {
        "available": True,
        "submitted": True,
        "reviewed": reviewed,
        "status": "graded" if reviewed else "pending_review",
        "status_label": "已完成" if reviewed else "待批阅",
        "assignment_status": assignment_status,
        "title": title,
        "total_score": total_score,
        "full_score": full_score,
        "score_text": total_text,
        "teacher_comment": teacher_comment,
        "total_questions": len(questions),
        "questions": questions,
        "summary": summary,
        "progress": progress,
        "message": message,
    }
