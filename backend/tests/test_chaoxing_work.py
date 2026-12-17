"""学习通 doWork 提交页解析与表单构造测试。"""
from __future__ import annotations

import base64
from datetime import datetime
import json
from urllib.parse import unquote

from app.services.chaoxing_work import (
    answer_to_form_value,
    build_attachment_iframe_html,
    build_form_data,
    build_submit_url,
    describe_unavailable_work_page,
    parse_work_window,
    parse_work_page,
    text_to_editor_html,
)

_HTML = """
<html><body>
<form action="/mooc-ans/work/addStudentWorkNewWeb?_classId=100000001&courseid=100000002&token=abc&totalQuestionNum=xyz"
      method="post" id="submitForm" name="submitForm">
  <input type="hidden" id="courseId" name="courseId" value="100000002" />
  <input type="hidden" id="classId" name="classId" value="100000001" />
  <input type="hidden" id="cpi" name="cpi" value="100000003" />
  <input type="hidden" id="workId" name="workRelationId" value="100000004" />
  <input type="hidden" id="answerId" name="workAnswerId" value="100000005" />
  <input type="hidden" id="pyFlag" name="pyFlag" value="" />
  <input type="hidden" id="questionIds" name="answerwqbid" value="" />
  <input type="hidden" id="uploadTimeStamp" value="1700000000000" />
  <input type="hidden" id="userId" value="900000001" />
  <input type="hidden" id="uploadEnc" value="0123456789abcdef0123456789abcdef" />
  <div class="padBom50 questionLi fontLabel singleQuesId" typeName="报告" id="question100000006" data="100000006">
    <h3>1. 自我成长报告</h3>
    <input type="hidden" id="answertype100000006" name="answertype100000006" value="4" />
    <textarea id="answer100000006" name="answer100000006"></textarea>
  </div>
</form>
</body></html>
"""


def test_parse_work_page() -> None:
    parsed = parse_work_page(_HTML)
    assert parsed["action"].startswith("/mooc-ans/work/addStudentWorkNewWeb?")
    assert parsed["method"] == "POST"
    assert parsed["questions"] == [
        {
            "qid": "100000006",
            "type_code": "4",
            "type_name": "报告",
            "qtype": "short",
            "index": 1,
        }
    ]
    assert parsed["base_data"]["courseId"] == "100000002"
    assert parsed["base_data"]["workRelationId"] == "100000004"
    assert parsed["upload"]["enc"] == "0123456789abcdef0123456789abcdef"
    assert parsed["upload"]["uid"] == "900000001"
    assert "ueditorupload/attachment" in parsed["upload"]["url"]


def test_build_submit_url_adds_parameters() -> None:
    parsed = parse_work_page(_HTML)
    url = build_submit_url(
        parsed["action"],
        "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/dowork?workId=100000004",
    )
    assert url.startswith("https://mooc1-api.chaoxing.com/mooc-ans/work/addStudentWorkNewWeb?")
    assert "token=abc" in url
    assert "pyFlag=" in url
    assert "ua=pc" in url
    assert "formType=post" in url
    assert "saveStatus=1" in url
    assert "version=1" in url


def test_text_to_editor_html() -> None:
    html = text_to_editor_html("# 标题\n第一段\n\n第二段 <b>&")
    assert html == "<p>标题<br>第一段</p><p>第二段 &lt;b&gt;&amp;</p>"


def test_judge_answer_encodes_to_chaoxing_boolean_values() -> None:
    meta = {"qtype": "judge", "type_code": "3"}
    assert answer_to_form_value(meta, "正确") == "true"
    assert answer_to_form_value(meta, "错误") == "false"
    assert answer_to_form_value(meta, "对") == "true"
    assert answer_to_form_value(meta, "错") == "false"
    assert answer_to_form_value(meta, "A") == "true"
    assert answer_to_form_value(meta, "B") == "false"


def test_single_and_multi_choice_keep_letters() -> None:
    assert answer_to_form_value({"qtype": "single", "type_code": "0"}, "D") == "D"
    assert answer_to_form_value({"qtype": "multi", "type_code": "1"}, "A,B") == "A,B"


def test_describe_expired_work_preview_page() -> None:
    html = (
        "<html><title>查看详情</title><body>"
        "<div>作业详情</div><div>20261208-实验十</div>"
        "<div>作答时间: 12-08 16:45 至 12-13 23:59</div>"
        "<div>提交时，只能提交DOCX文档，文件名改为“学号-姓名-实验十”</div>"
        "</body></html>"
    )
    msg = describe_unavailable_work_page(html, now=datetime(2026, 12, 18, 0, 27))
    assert "已超过截止时间" in msg
    assert "2026-12-13 23:59" in msg


def test_describe_not_started_work_preview_page() -> None:
    html = "<html><body>作答时间：2099-01-01 09:00 至 2099-01-01 11:00</body></html>"
    msg = describe_unavailable_work_page(html, now=datetime(2026, 12, 18, 0, 27))
    assert "尚未开始作答" in msg
    assert "2026" in msg or "2099" in msg


def test_parse_work_window_returns_start_and_end() -> None:
    html = "<html><body>作答时间: 12-08 16:45 至 12-13 23:59</body></html>"
    window = parse_work_window(html, now=datetime(2026, 12, 18, 0, 27))
    assert window == {"start": "2026-12-08 16:45", "end": "2026-12-13 23:59"}


def test_attachment_iframe_html() -> None:
    upload = {
        "state": "SUCCESS",
        "url": "https://mooc1-api.chaoxing.com/ananas/status?objectId=abc123",
        "original": "测试学生202600000001.pdf",
        "fileType": ".pdf",
        "size": 175601,
    }
    html = build_attachment_iframe_html(upload)
    assert "attach-iframe" in html
    assert 'objectid="abc123"' in html
    assert 'filename="测试学生202600000001.pdf"' in html
    assert 'filetype="pdf"' in html
    assert 'filesize="175601"' in html
    import re

    m = re.search(r'\bname="([^"]+)"', html)
    assert m
    decoded = unquote(base64.b64decode(m.group(1)).decode("ascii"))
    obj = json.loads(decoded)
    assert obj["objectid"] == "abc123"
    assert obj["name"] == "测试学生202600000001.pdf"
    assert obj["type"] == "pdf"


def test_build_form_data_with_attachment() -> None:
    parsed = parse_work_page(_HTML)
    data = build_form_data(
        parsed,
        {1: "我的第一段。\n\n我的第二段。"},
        ['<div class="editor-iframe"></div>'],
        py_flag="",
    )
    assert data["answerwqbid"] == "100000006,"
    assert data["pyFlag"] == ""
    assert data["answertype100000006"] == "4"
    assert data["answer100000006"].startswith("<p>我的第一段。</p><p>我的第二段。</p>")
    assert data["answer100000006"].endswith('<div class="editor-iframe"></div>')
    assert data["workRelationId"] == "100000004"
