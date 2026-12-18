"""学习通成绩与逐题批阅/审批进度解析测试。"""
from __future__ import annotations

from app.services.chaoxing_grade import parse_work_grade_page


def _graded_html() -> str:
    return """
    <html><body>
      <div class="fanyaMarking TiMu">
        <div class="borderBom padBom20 detailsHead">
          <h2 class="mark_title">平时作业-5</h2>
          <span>满分: 100</span>
          <span class="resultNum"><i class="custom-style">86.6</i>分</span>
        </div>
        <div class="mark_table">
          <div class="questionLi">
            <h3 class="mark_name colorDeep">1. (单选题)第一道选择题</h3>
            <ul class="mark_letter qtDetail"><li>A. 选项 A</li><li>B. 选项 B</li></ul>
            <div class="mark_answer">
              <span class="stuAnswerContent">A</span>
              <span class="rightAnswerContent workTextWrap">B</span>
              <div class="totalScore fr"><i>0</i>分</div>
              <div class="analysisDiv"><div class="analysis"><span class="qtAnalysis">第一题解析</span></div></div>
            </div>
          </div>
          <div class="questionLi">
            <h3 class="mark_name colorDeep">2. (判断题)第二道判断题</h3>
            <div class="mark_answer">
              <span class="stuAnswerContent">对</span>
              <span class="rightAnswerContent">对</span>
              <div class="totalScore fr"><i>100</i>分</div>
            </div>
          </div>
        </div>
      </div>
    </body></html>
    """


def test_parse_graded_work_with_per_question_scores() -> None:
    result = parse_work_grade_page(
        _graded_html(), "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/view?workId=1"
    )
    assert result["available"] is True
    assert result["submitted"] is True
    assert result["reviewed"] is True
    assert result["status"] == "graded"
    assert result["status_label"] == "已完成"
    assert result["assignment_status"] == "已完成"
    assert result["title"] == "平时作业-5"
    assert result["total_score"] == 86.6
    assert result["full_score"] == 100
    assert result["total_questions"] == 2
    assert result["summary"] == {"correct": 1, "wrong": 1, "partial": 0, "graded": 0, "ungraded": 0}
    assert [s["state"] for s in result["progress"]] == ["done", "done", "done"]
    q1, q2 = result["questions"]
    assert q1["index"] == 1 and q1["qtype"] == "单选题"
    assert q1["user_answer"] == "A" and q1["correct_answer"] == "B"
    assert q1["score"] == 0.0 and q1["judge"] == "wrong"
    assert q1["analysis"] == "第一题解析"
    assert q2["judge"] == "correct" and q2["score"] == 100.0


def test_parse_pending_review_work() -> None:
    html = """
    <html><body><div class="fanyaMarking">
      <div class="borderBom padBom20 detailsHead">
        <h2 class="mark_title">平时作业-1</h2><span>满分: 100</span><span>智能分析</span>
      </div>
      <div class="questionLi">
        <h3 class="mark_name">1. (单选题)尚未批阅的题目</h3>
        <div class="mark_answer">
          <span class="stuAnswerContent">D</span>
          <span class="rightAnswerContent">D</span>
        </div>
      </div>
    </div></body></html>
    """
    result = parse_work_grade_page(
        html, "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/view?workId=100000010"
    )
    assert result["submitted"] is True
    assert result["reviewed"] is False
    assert result["status"] == "pending_review"
    assert result["status_label"] == "待批阅"
    assert result["total_score"] is None
    assert result["assignment_status"] == "待批阅"
    assert result["summary"]["ungraded"] == 1
    assert result["questions"][0]["score"] is None
    assert result["questions"][0]["judge_label"] == "待批阅"
    assert [s["state"] for s in result["progress"]] == ["done", "active", "pending"]


def test_parse_teacher_comment_and_single_file_question_score() -> None:
    html = """
    <html><body><div class="fanyaMarking">
      <div class="detailsHead">
        <h2 class="mark_title">20261020-实验五</h2><span>满分: 100</span>
        <span class="resultNum">98分</span>
      </div>
      <div class="borderBox marTop30 ans-cc fontLabel">
        <h2 class="tit">作业批语：</h2>
        <div class="pcon workTextWrap">步骤完整，成绩：内容77分＋格式25分＝98分。</div>
      </div>
      <div class="questionLi">
        <h3 class="mark_name">1. (其它) 提交 DOCX 文档</h3>
        <div class="mark_answer">
          <div class="totalScore fr">0分</div>
        </div>
      </div>
    </div></body></html>
    """
    result = parse_work_grade_page(
        html, "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/view?workId=100000007"
    )
    assert result["reviewed"] is True
    assert result["total_score"] == 98.0
    assert "步骤完整" in result["teacher_comment"]
    q = result["questions"][0]
    assert q["score"] == 98.0
    assert q["judge"] == "graded" and q["judge_label"] == "已评分"


def test_parse_subjective_writing_score_is_graded_not_partial() -> None:
    html = """
    <html><body><div class="fanyaMarking">
      <div class="detailsHead"><h2 class="mark_title">英语写作</h2><span class="resultNum">80.1分</span></div>
      <div class="questionLi">
        <h3 class="mark_name">1. (写作题) Write a formal letter</h3>
        <div class="mark_answer">
          <div class="mark_answer_key">
            <dl class="mark_fill colorDeep">
              <dt>我的答案 <div class="mark_score"><div class="totalScore fr">80.1分</div></div></dt>
              <dd class="stuAnswerContent reserve-newline">My submitted letter</dd>
            </dl>
          </div>
          <span class="rightAnswerContent workTextWrap">Sample reference letter</span>
        </div>
      </div>
    </div></body></html>
    """
    result = parse_work_grade_page(
        html, "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/view?workId=100000011"
    )
    q = result["questions"][0]
    assert q["score"] == 80.1
    assert q["judge"] == "graded"
    assert q["judge_label"] == "已评分"
    assert result["summary"]["graded"] == 1


def test_parse_dowork_page_reports_not_submitted() -> None:
    html = """
    <html><body><div class="fanyaMarking">
      <div class="detailsHead"><h2 class="mark_title">第五次作业</h2></div>
      <div class="questionLi"><h3 class="mark_name">1. (单选题)未提交的题目</h3></div>
      <form id="submitForm"><div class="totalScore">10分</div></form>
    </div></body></html>
    """
    result = parse_work_grade_page(
        html,
        "https://mooc1-api.chaoxing.com/mooc-ans/mooc2/work/dowork?workId=100000012",
        status_hint="待批阅",
    )
    assert result["available"] is False
    assert result["submitted"] is False
    assert result["status"] == "not_submitted"
    assert result["questions"] == []
    assert "未查询到" in result["message"]
