"""作业题目解析测试（基于 dowork 页真实 HTML 结构）。"""
from __future__ import annotations

from app.services.chaoxing import ChaoxingClient

_HTML = """
<div class="whiteDiv">
  <div class="padBom50 questionLi fontLabel singleQuesId" typeName="单选题" id="question1" data="1">
    <h3 class="mark_name colorDeep fontLabel workTextWrap">1.<span class="colorShallow">(单选题)</span>关于机器学习的说法，正确的是(&nbsp;&nbsp;)</h3>
    <input type="hidden" name="answertype1" value="0"/>
    <div class="stem_answer qtDetail">
      <div class="clearfix answerBg workTextWrap" qid="1" qtype="0">
        <span data="A" class="choice1 num_option fl">A</span>
        <div class="fl answer_p"><p>选项甲</p></div>
      </div>
      <div class="clearfix answerBg workTextWrap" qid="1" qtype="0">
        <span data="B" class="choice1 num_option fl">B</span>
        <div class="fl answer_p"><p>选项乙</p></div>
      </div>
    </div>
  </div>
  <div class="padBom50 questionLi fontLabel singleQuesId" typeName="简答题" id="question2" data="2">
    <h3 class="mark_name colorDeep fontLabel workTextWrap">2.<span class="colorShallow">(简答题)</span>学号+姓名</h3>
    <input type="hidden" name="answertype2" value="4"/>
    <div class="stem_answer"><textarea id="answer2" name="answer2"></textarea></div>
  </div>
</div>
"""


def test_parse_questions() -> None:
    qs = ChaoxingClient._parse_questions(_HTML)
    assert len(qs) == 2
    assert qs[0].qtype == "single"
    assert "机器学习" in qs[0].title
    assert qs[0].options == ["A. 选项甲", "B. 选项乙"]
    assert qs[1].qtype == "short"
    assert qs[1].title == "学号+姓名"
    assert qs[1].options == []


def test_parse_deadline() -> None:
    import re

    d = ChaoxingClient._parse_deadline("480小时38分钟")
    assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", d)
    assert ChaoxingClient._parse_deadline("") == ""
    assert ChaoxingClient._parse_deadline("已结束") == ""
