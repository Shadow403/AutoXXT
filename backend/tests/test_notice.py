"""收件箱通知解析与分类测试（基于真实接口返回结构）。"""
from __future__ import annotations

from datetime import datetime

from app.models.schemas import Assignment, Notice, NoticeKind
from app.services.notice_processor import (
    _content_field,
    classify_exam_notice,
    enrich_notices,
    parse_notice_item,
)


def _real_online_notice() -> dict:
    return {
        "title": "作业结束提醒",
        "content": "课程名称：Linux操作系统\r作业名称：20261020-实验五\r你的作业还有24个小时就要结束，请尽快作答",
        "createrName": "学习通知",
        "completeTime": "2026-10-31 00:04:13",
        "isread": 1,
        "idCode": "00000000000000000000000000000000",
        "attachment": (
            '[{"attachmentType":25,"att_web":{'
            '"examOrWorkId":100000007,"examOrWork":"work","clazzId":100000009,'
            '"title":"20261020-实验五","courseId":100000008,'
            '"url":"https://mooc1-api.chaoxing.com/examApi/intoexamorwork?taskrefId=100000007&enc=abc"'
            '}}]'
        ),
        "extendParam": {"cparams": '{"funConfig":{"funTag":1,"content":{"courseId":100000008}}}'},
    }


def _real_activity_notice() -> dict:
    return {
        "title": "活动结束提醒",
        "content": "课程名称：军事理论\r活动名称：随堂练习\r还有5分钟就要结束，请尽快作答!",
        "idCode": "X",
        "attachment": (
            '[{"attachmentType":3,"att_subject":{"subjectTitle":"随堂练习",'
            '"subjectLink":"https://mobilelearn.chaoxing.com/widget/quiz/proxyTestAttendUrl?activeId=1"}}]'
        ),
    }


def _real_plain_notice() -> dict:
    return {"title": "期中考试安排", "content": "期中考试将于下周一进行。", "idCode": "Y", "isread": 0}


def test_parse_online_notice() -> None:
    n = parse_notice_item(_real_online_notice())
    assert n.kind == NoticeKind.ONLINE
    assert n.type_name == "作业"
    assert n.course_name == "Linux操作系统"
    assert n.title == "20261020-实验五"
    assert "intoexamorwork" in n.url
    assert n.is_read is True


def test_parse_activity_notice() -> None:
    n = parse_notice_item(_real_activity_notice())
    assert n.kind == NoticeKind.OTHER
    assert n.type_name == "活动"


def test_parse_plain_notice() -> None:
    n = parse_notice_item(_real_plain_notice())
    assert n.kind == NoticeKind.OTHER
    assert n.is_read is False


def test_content_field() -> None:
    assert _content_field("课程名称：Linux操作系统\r作业名称：x", "课程名称") == "Linux操作系统"
    assert _content_field("课程名称：高数\r作业名称：y", "作业名称") == "y"


def test_parse_exam_notice() -> None:
    item = _real_online_notice()
    item["attachment"] = item["attachment"].replace('"work"', '"exam"')
    n = parse_notice_item(item)
    assert n.kind == NoticeKind.ONLINE
    assert n.type_name == "考试"
    assert n.is_exam is True


def _exam_notice(**overrides) -> Notice:
    data = dict(
        notice_id="exam-1",
        kind=NoticeKind.ONLINE,
        is_exam=True,
        type_name="考试",
        title="期末考试",
        content="请在规定时间内完成考试。",
        course_name="高等数学",
        url="https://mooc1-api.chaoxing.com/examApi/intoexamorwork?workOrExam=exam&enc=abc",
    )
    data.update(overrides)
    return Notice(**data)


def test_exam_ready_on_computer() -> None:
    state, message = classify_exam_notice(_exam_notice(), now=datetime(2026, 12, 17, 10, 0))
    assert state == "ready"
    assert "电脑端" in message


def test_exam_mobile_only_hint() -> None:
    n = _exam_notice(content="本考试仅支持手机端作答，请使用学习通APP完成。")
    state, message = classify_exam_notice(n)
    assert state == "mobile_only"
    assert "手机" in message
    n2 = _exam_notice(content="正常考试", url="https://mobilelearn.chaoxing.com/exam?id=1")
    assert classify_exam_notice(n2)[0] == "mobile_only"


def test_exam_not_started_hint() -> None:
    n = _exam_notice(content="考试开始时间：2099-01-01 09:00\n结束时间：2099-01-01 11:00")
    state, message = classify_exam_notice(n, now=datetime(2026, 12, 17, 10, 0))
    assert state == "not_started"
    assert "2099-01-01 09:00" in message
    n2 = _exam_notice(content="作答时间未到，请稍候")
    assert classify_exam_notice(n2)[0] == "not_started"
    n3 = _exam_notice(exam_start_time="2099-01-01 09:00")
    assert classify_exam_notice(n3, now=datetime(2026, 12, 17, 10, 0))[0] == "not_started"


def test_exam_ended_and_unavailable_hint() -> None:
    ended = _exam_notice(content="考试时间：2020-01-01 09:00-2020-01-01 11:00")
    assert classify_exam_notice(ended, now=datetime(2026, 12, 17, 10, 0))[0] == "ended"
    assert classify_exam_notice(_exam_notice(content="考试已结束"))[0] == "ended"
    unavailable = _exam_notice(url="")
    state, message = classify_exam_notice(unavailable)
    assert state == "unavailable"
    assert "电脑端" in message


def test_enrich_homework_shows_assignment_status() -> None:
    notice = parse_notice_item(_real_online_notice())
    assignments = [
        Assignment(
            assignment_id="100000007",
            course_id="100000008",
            course_name="Linux操作系统",
            title="20261020-实验五",
            status="已完成",
            deadline="2026-10-31 00:04",
        )
    ]
    enriched = enrich_notices([notice], assignments)[0]
    assert enriched.assignment_id == "100000007"
    assert enriched.assignment_status == "已完成"
    assert enriched.assignment_deadline == "2026-10-31 00:04"


def test_enrich_exam_does_not_link_as_homework() -> None:
    n = _exam_notice()
    assignments = [
        Assignment(
            assignment_id="exam-1",
            course_id="",
            course_name="",
            title="期末考试",
            status="未提交",
        )
    ]
    enriched = enrich_notices([n], assignments)[0]
    assert enriched.is_exam is True
    assert enriched.exam_state == "ready"
    assert enriched.assignment_id == ""


def test_docx_extract_includes_table_text() -> None:
    """docx 文本抽取必须包含表格内容（实验报告要求都在表格里）。"""
    import io

    import docx

    from app.services.notice_processor import extract_text_from_bytes

    d = docx.Document()
    d.add_paragraph("这是正文")
    t = d.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text = "实验过程："
    t.rows[0].cells[1].text = "使用DCR用户登录系统"
    t.rows[1].cells[0].text = "实验总结："
    t.rows[1].cells[1].text = "本次实验学会了文件权限"

    buf = io.BytesIO()
    d.save(buf)
    text = extract_text_from_bytes("test.docx", buf.getvalue())

    assert "这是正文" in text
    assert "实验过程：" in text
    assert "使用DCR用户登录系统" in text
    assert "本次实验学会了文件权限" in text
