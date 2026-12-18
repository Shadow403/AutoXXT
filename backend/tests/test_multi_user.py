"""多用户数据隔离：学习通 uid 作为用户文档归属主键；历史账号恢复登录。"""
from __future__ import annotations

import uuid
import asyncio
from datetime import datetime

from fastapi.testclient import TestClient

from app.api import auth as auth_api
from app.core.storage import (
    assignments_store,
    config_store,
    reports_store,
    sessions_store,
    tasks_store,
)
from app.main import app
from app.models.schemas import Assignment
from app.services.templates import create_template, delete_template, get_template, list_templates


def _session(uid: str, nickname: str) -> str:
    token = f"pytestmulti{uuid.uuid4().hex[:10]}"
    sessions_store.save(token, {"confirmed": True, "uid": uid, "nickname": nickname})
    return token


def _task(task_id: str, aid: str) -> dict:
    now = datetime.now().astimezone().isoformat()
    return {
        "task_id": task_id, "assignment_id": aid, "assignment_title": "任务",
        "course_name": "课程", "status": "done", "auto_submit": False,
        "total_questions": 1, "answers": [], "report_id": task_id,
        "created_at": now, "updated_at": now,
    }


def test_user_scoped_store_isolates_keys_and_preserves_colons() -> None:
    old_store = tasks_store.for_user("uid-old")
    new_store = tasks_store.for_user("uid-new")
    key = f"pytestiso-{uuid.uuid4().hex[:8]}"
    legacy = tasks_store.for_user("legacy")
    try:
        old_store.save(key, {"who": "old"})
        new_store.save(key, {"who": "new"})
        assert old_store.load(key) == {"who": "old"}
        assert new_store.load(key) == {"who": "new"}
        assert legacy.load(key) is None
        assert key in old_store.keys() and key in new_store.keys()
        assert old_store.load(key) == {"who": "old"}
        # 风险缓存 key 含冒号，保留冒号以支持按前缀失效
        rk = "latest:assignment123"
        old_store.save(rk, {"x": 1})
        assert old_store.load(rk) == {"x": 1}
        assert "latest:assignment123" in old_store.keys()
    finally:
        old_store.delete(key)
        new_store.delete(key)
        old_store.delete("latest:assignment123")


def test_student_profile_is_isolated_per_chaoxing_account() -> None:
    old_token = _session("uid-old-profile", "测试学生")
    new_token = _session("uid-new-profile", "测试用户乙")
    old_headers = {"Authorization": f"Bearer {old_token}"}
    new_headers = {"Authorization": f"Bearer {new_token}"}
    client = TestClient(app)
    try:
        r = client.put("/api/student", headers=old_headers, json={
            "name": "测试学生", "student_id": "202600000001", "school": "示例大学",
        })
        assert r.status_code == 200 and r.json()["data"]["name"] == "测试学生"

        # 新账号未保存档案前：只能使用当前登录会话的昵称/UID，不能读到旧账号档案
        r_new = client.get("/api/student", headers=new_headers)
        assert r_new.status_code == 200
        data_new = r_new.json()["data"]
        assert data_new["name"] == "测试用户乙"
        assert data_new["uid"] == "uid-new-profile"
        assert data_new["student_id"] == ""
        assert "测试学生" not in str(data_new) and "202600000001" not in str(data_new)

        # 新账号保存自己的档案后，旧账号数据保持不变
        r_save = client.put("/api/student", headers=new_headers, json={
            "name": "测试用户乙", "student_id": "202600000001", "school": "测试大学",
        })
        assert r_save.status_code == 200
        r_old = client.get("/api/student", headers=old_headers)
        assert r_old.json()["data"]["name"] == "测试学生"
        assert r_old.json()["data"]["student_id"] == "202600000001"
        r_new2 = client.get("/api/student", headers=new_headers)
        assert r_new2.json()["data"]["student_id"] == "202600000001"
    finally:
        sessions_store.delete(old_token)
        sessions_store.delete(new_token)
        config_store.for_user("uid-old-profile").delete("student_profile")
        config_store.for_user("uid-new-profile").delete("student_profile")


def test_templates_are_isolated_by_uid() -> None:
    aid = f"pytest-tpl-{uuid.uuid4().hex[:8]}"
    try:
        old = asyncio.run(create_template(aid, "old.txt", b"old template", "text/plain", uid="uid-old"))
        assert list_templates(aid, uid="uid-old")
        assert list_templates(aid, uid="uid-new") == []
        assert get_template(old["template_id"], uid="uid-new") is None
        assert get_template(old["template_id"], uid="uid-old") is not None
        assert delete_template(aid, old["template_id"], uid="uid-new") is False
        assert delete_template(aid, old["template_id"], uid="uid-old") is True
    finally:
        for t in list_templates(aid, uid="uid-old"):
            delete_template(aid, t["template_id"], uid="uid-old")


def test_tasks_reports_and_assignments_are_isolated_by_uid() -> None:
    old_token = _session("uid-old-data", "测试学生")
    new_token = _session("uid-new-data", "测试用户乙")
    old_headers = {"Authorization": f"Bearer {old_token}"}
    new_headers = {"Authorization": f"Bearer {new_token}"}
    tid = f"pytest-task-{uuid.uuid4().hex[:8]}"
    aid = f"pytest-assign-{uuid.uuid4().hex[:8]}"
    old_store_tasks = tasks_store.for_user("uid-old-data")
    old_store_reports = reports_store.for_user("uid-old-data")
    old_store_assignments = assignments_store.for_user("uid-old-data")
    now = datetime.now().astimezone()
    client = TestClient(app)
    try:
        old_store_tasks.save(tid, _task(tid, aid))
        old_store_reports.save(tid, {
            "report_id": tid, "task_id": tid, "assignment_id": aid,
            "assignment_title": "旧账号报告", "course_name": "旧课程",
            "created_at": now.isoformat(), "summary": {}, "answers": [], "markdown": "",
        })
        old_store_assignments.save(aid, Assignment(
            assignment_id=aid, course_id="c", course_name="旧课程", title="旧账号作业"
        ).model_dump(mode="json"))

        # 旧账号能看到
        assert client.get(f"/api/tasks/{tid}", headers=old_headers).status_code == 200
        assert client.get(f"/api/reports/{tid}", headers=old_headers).status_code == 200
        # 新账号看不到旧账号任务/报告（列表为空，按 id 取 404）
        new_tasks = client.get("/api/tasks", headers=new_headers)
        assert new_tasks.status_code == 200
        assert all(t["task_id"] != tid for t in new_tasks.json()["data"])
        new_reports = client.get("/api/reports", headers=new_headers)
        assert new_reports.status_code == 200
        assert all(r["report_id"] != tid for r in new_reports.json()["data"])
        assert client.get(f"/api/tasks/{tid}", headers=new_headers).status_code == 404
        assert client.get(f"/api/reports/{tid}", headers=new_headers).status_code == 404
        # 模板接口也看不到/不能操作用户不拥有的作业资料
        r = client.get(f"/api/assignments/{aid}/templates", headers=new_headers)
        assert r.status_code == 200 and r.json()["data"] == []
        r2 = client.post(f"/api/assignments/{aid}/templates", headers=new_headers,
                         files={"file": ("x.txt", b"x", "text/plain")})
        assert r2.status_code == 404
    finally:
        old_store_tasks.delete(tid)
        old_store_reports.delete(tid)
        old_store_assignments.delete(aid)
        sessions_store.delete(old_token)
        sessions_store.delete(new_token)


def test_restore_login_validates_session_and_chaoxing_cookie(monkeypatch) -> None:
    token = _session("uid-restore", "测试用户乙")
    client = TestClient(app)
    # 本测试验证每次远端校验逻辑；关闭短期校验缓存
    monkeypatch.setattr(auth_api, "_RESTORE_VERIFY_TTL_SECONDS", 0)

    class FreshClient:
        name = "ChaoxingClient"

        def __init__(self, fresh):
            self.fresh = fresh

        async def get_profile(self):
            return self.fresh

        async def close(self):
            pass

    try:
        monkeypatch.setattr(auth_api, "build_client", lambda data: FreshClient(
            {"uid": "uid-restore", "nickname": "测试用户乙", "school": "测试大学"}
        ))
        r = client.post("/api/auth/restore", json={"token": token})
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["uid"] == "uid-restore" and data["nickname"] == "测试用户乙"
        assert data["token"] == token and data["school"] == "测试大学"

        # 学习通 Cookie 过期：只剩默认昵称且无学校 → 401，需重新扫码/密码登录
        monkeypatch.setattr(auth_api, "build_client", lambda data: FreshClient(
            {"uid": "uid-restore", "nickname": "学习通用户", "school": ""}
        ))
        r2 = client.post("/api/auth/restore", json={"token": token})
        assert r2.status_code == 401
        assert "过期" in r2.json()["messgae"]

        # 不存在 token
        r3 = client.post("/api/auth/restore", json={"token": "not-exists-token"})
        assert r3.status_code == 401
    finally:
        sessions_store.delete(token)


def test_restore_login_reuses_recent_verification_cache(monkeypatch) -> None:
    token = _session("uid-cache", "缓存用户")
    client = TestClient(app)
    calls: list[dict] = []

    class FreshClient:
        name = "ChaoxingClient"

        def __init__(self, fresh: dict) -> None:
            calls.append(fresh)

        async def get_profile(self) -> dict:
            return calls[-1]

        async def close(self) -> None:
            pass

    try:
        monkeypatch.setattr(
            auth_api,
            "build_client",
            lambda data: FreshClient(
                {
                    "uid": "uid-cache",
                    "nickname": "缓存用户",
                    "school": "缓存大学",
                    "avatar": "https://photo.chaoxing.com/p/uid-cache_100",
                }
            ),
        )
        r1 = client.post("/api/auth/restore", json={"token": token})
        assert r1.status_code == 200, r1.text
        assert len(calls) == 1
        # TTL 内再次切换：直接使用缓存校验结果，不再请求学习通
        r2 = client.post("/api/auth/restore", json={"token": token})
        assert r2.status_code == 200, r2.text
        assert len(calls) == 1
        data = r2.json()["data"]
        assert data["nickname"] == "缓存用户"
        assert data["school"] == "缓存大学"
    finally:
        sessions_store.delete(token)
