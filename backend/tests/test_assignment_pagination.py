"""学习通「我的作业」分页解析：必须遍历所有 pageNum。"""
from __future__ import annotations

import asyncio

from app.models.schemas import Course
from app.services.chaoxing import ChaoxingClient


def _item(
    wid: str,
    title: str,
    status: str = "未提交",
    course: str = "计算机网络技术",
    remaining: str = "",
    course_id: str = "100",
) -> str:
    time_html = f'<div class="time notOver">剩余{remaining}</div>' if remaining else ""
    return (
        f'<li data="https://mooc1-api.chaoxing.com/examApi/intoexamorwork?workId={wid}'
        f'&courseId={course_id}&classId=1&enc=x">'
        f'<p class="overHidden2 fl">{title}</p>'
        f'<span class="stuStatus statusbg">{status}</span>'
        f'<span class="courseName">《{course}》</span>{time_html}</li>'
    )


def _page(items: list[str], total_pages: int | None = None) -> str:
    paging = (
        f'<script>$("#page").paging({{ nowPage : 1, pageNum : {total_pages} }});</script>'
        if total_pages is not None
        else ""
    )
    return "<html><body><ul>" + "".join(items) + "</ul>" + paging + "</body></html>"


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeClient:
    def __init__(self, pages: dict[int, str]) -> None:
        self.pages = pages
        self.calls: list[int] = []

    async def get(self, url: str, params: dict | None = None) -> _Response:
        page = int((params or {}).get("pageNum", 1))
        self.calls.append(page)
        return _Response(self.pages.get(page, _page([])))


def test_list_assignments_paginates_three_pages() -> None:
    client = object.__new__(ChaoxingClient)
    fake = _FakeClient(
        {
            1: _page([_item("1", "第一页作业", remaining="3小时20分钟")], total_pages=3),
            2: _page([_item("2", "第二页作业", status="待重做"), _item("3", "第二页实验")]),
            3: _page([_item("4", "第三页已完成", status="已完成"), _item("5", "第三页待批阅", status="待批阅")]),
        }
    )
    client._client = fake  # type: ignore[attr-defined]

    assignments = asyncio.run(client.list_assignments())

    assert fake.calls == [1, 2, 3]
    assert [a.assignment_id for a in assignments] == ["1", "2", "3", "4", "5"]
    assert [a.title for a in assignments] == ["第一页作业", "第二页作业", "第二页实验", "第三页已完成", "第三页待批阅"]
    assert [a.status for a in assignments] == ["未提交", "待重做", "未提交", "已完成", "待批阅"]
    # 第一页有剩余时间 → deadline 被换算；后两页无剩余时间 → deadline 为空串（与学习通列表一致）
    assert assignments[0].deadline != ""
    assert assignments[1].deadline == "" and assignments[3].deadline == ""
    assert assignments[0].course_name == "计算机网络技术"


def test_list_assignments_stops_when_page_repeats_or_empty() -> None:
    client = object.__new__(ChaoxingClient)
    item = _item("10", "无分页脚本")
    fake = _FakeClient({1: _page([item]), 2: _page([item]), 3: _page([item])})
    client._client = fake  # type: ignore[attr-defined]

    assignments = asyncio.run(client.list_assignments())

    # 第 1 页没有 pageNum 信息；第 2 页重复相同数据（added=0）后应立即停止
    assert fake.calls == [1, 2]
    assert [a.assignment_id for a in assignments] == ["10"]


def test_list_assignments_course_filter_applies_after_merging_pages() -> None:
    client = object.__new__(ChaoxingClient)
    fake = _FakeClient(
        {
            1: _page([_item("1", "A课程作业", course="A课程")], total_pages=2),
            2: _page([_item("2", "B课程作业", course="B课程", course_id="200")]),
        }
    )
    client._client = fake  # type: ignore[attr-defined]

    result = asyncio.run(client.list_assignments(Course(course_id="200", name="B课程")))

    assert [a.assignment_id for a in result] == ["2"]
    assert fake.calls == [1, 2]


def test_list_assignments_skips_nonstandard_mobilelearn_items_without_workid() -> None:
    """新账号的实训/小组活动链接没有 workId，不应生成空 assignment_id 导致写库 500。"""
    client = object.__new__(ChaoxingClient)
    mobile_item = (
        '<li data="https://mobilelearn.chaoxing.com/page/renwuNew/stu/'
        'taskDetailStuForAnswer_new?courseId=100000013&classId=100000014&activeId=1700000000001">'
        '<p class="overHidden2 fl">实训项目1：选址与设施布置</p>'
        '<span class="stuStatus statusbg">未提交</span>'
        '<span class="courseName">《运营管理》</span></li>'
    )
    fake = _FakeClient({
        1: _page([_item("101", "标准作业"), mobile_item], total_pages=1),
    })
    client._client = fake  # type: ignore[attr-defined]

    assignments = asyncio.run(client.list_assignments())

    assert [a.assignment_id for a in assignments] == ["101"]
    assert [a.title for a in assignments] == ["标准作业"]
    assert all(str(a.assignment_id).strip() for a in assignments)
