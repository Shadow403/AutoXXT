"""报告生成。

为每份作业生成独立报告：结构化摘要 + 可导出的 Markdown 全文。
报告与目标作业一一对应（通过 assignment_id / task_id 关联）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.models.schemas import Assignment, Question
from app.services.text_normalize import normalize_data


def _qtype_name(qtype: str) -> str:
    return {
        "single": "单选题",
        "multi": "多选题",
        "judge": "判断题",
        "fill": "填空题",
        "short": "简答题",
    }.get(qtype, qtype)


def _render_answers(questions: list[Question]) -> str:
    lines: list[str] = []
    for q in questions:
        lines.append(f"### 第 {q.index} 题（{_qtype_name(q.qtype)}）")
        lines.append(f"**题目：** {q.title}")
        if q.options:
            for i, opt in enumerate(q.options):
                prefix = chr(ord("A") + i)
                lines.append(f"- {prefix}. {opt}")
        conf = f"（置信度 {q.confidence:.0%}）" if q.confidence is not None else ""
        lines.append(f"**作答：** {q.answer or '（未作答）'}{conf}")
        lines.append("")
    return "\n".join(lines)


def generate_report(
    assignment: Assignment,
    questions: list[Question],
    *,
    task_id: str,
    provider: str,
    model: str,
    elapsed: float,
    auto_submit: bool,
) -> dict[str, Any]:
    """生成报告数据（结构化 + markdown）。

    返回 dict，包含 summary / answers / markdown 三部分，由调用方持久化到 reports_store。
    """
    now = datetime.now()
    total = len(questions)
    answered = sum(1 for q in questions if q.answer)
    # score 表示答案覆盖/作答完成比例（0~100 的百分比），不是老师评分
    score = round(answered / total * 100) if total else 0

    summary = {
        "assignment_id": assignment.assignment_id,
        "assignment_title": assignment.title,
        "course_name": assignment.course_name,
        "total": total,
        "answered": answered,
        "score": score,
        "provider": provider,
        "model": model,
        "elapsed_seconds": round(elapsed, 2),
        "auto_submit": auto_submit,
        "deadline": assignment.deadline,
        "status": assignment.status,
    }

    md_lines = [
        f"# 作业报告：{assignment.title}",
        "",
        f"- 课程：{assignment.course_name}",
        f"- 目标作业：{assignment.title}（ID: {assignment.assignment_id}）",
        f"- 生成时间：{now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 答题统计：共 {total} 题，已作答 {answered} 题，作答完成度 {score}%",
        f"- AI 提供方：{provider}（模型：{model}）",
        f"- 耗时：{elapsed:.2f} 秒",
        f"- 提交策略：{'自动提交' if auto_submit else '等待人工审核'}",
        "",
        "---",
        "",
        _render_answers(questions),
        "---",
        "",
        "> 本报告由系统自动生成，提交前请人工复核。",
    ]

    return normalize_data({
        "report_id": task_id,  # 报告与任务一一对应
        "task_id": task_id,
        "assignment_id": assignment.assignment_id,
        "assignment_title": assignment.title,
        "course_name": assignment.course_name,
        "created_at": now.isoformat(),
        "summary": summary,
        "answers": [q.model_dump() for q in questions],
        "markdown": "\n".join(md_lines),
    })
