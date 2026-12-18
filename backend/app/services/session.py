"""会话管理：持久化学习通登录态，按需重建客户端。

真实客户端基于 httpx，其 Cookie 需在多次请求间保持。会话管理器将 Cookie
（及二维码登录所需的 uuid/enc）持久化到 sessions_store，并在每次请求时
把 Cookie 恢复到新建的客户端上，从而做到「无状态 API + 有状态登录态」。
"""
from __future__ import annotations

import uuid as uuidlib
from typing import Any

from app.core.settings import get_settings
from app.core.storage import sessions_store
from app.services.chaoxing import (
    ChaoxingClient,
    ChaoxingClientBase,
    MockChaoxingClient,
    import_cookies,
)


class SessionManager:
    def __init__(self) -> None:
        self.store = sessions_store

    def new_session_id(self) -> str:
        return uuidlib.uuid4().hex

    # ---- 读 / 写 ----

    def get(self, session_id: str) -> dict[str, Any] | None:
        return self.store.load(session_id)

    def save_qr(self, session_id: str, uuid: str, enc: str, cookies: list[dict]) -> None:
        self.store.save(
            session_id,
            {
                "type": "qr",
                "confirmed": False,
                "uuid": uuid,
                "enc": enc,
                "cookies": cookies,
            },
        )

    def confirm(self, session_id: str, uid: str, nickname: str, cookies: list[dict]) -> None:
        data = self.get(session_id) or {}
        data.update(
            {
                "confirmed": True,
                "uid": uid,
                "nickname": nickname,
                "cookies": cookies,
            }
        )
        self.store.save(session_id, data)

    def save_password(self, session_id: str, uid: str, nickname: str, cookies: list[dict]) -> None:
        self.store.save(
            session_id,
            {
                "type": "password",
                "confirmed": True,
                "uid": uid,
                "nickname": nickname,
                "cookies": cookies,
            },
        )

    def is_confirmed(self, session_id: str) -> bool:
        data = self.get(session_id)
        return bool(data and data.get("confirmed"))

    def user_uid(self, session_id: str) -> str:
        """当前会话所属学习通账号 uid（用户数据隔离主键）。"""
        data = self.get(session_id) or {}
        return str(data.get("uid") or "").strip()

    def remove(self, session_id: str) -> None:
        self.store.delete(session_id)

    def online_user_count(self) -> int:
        """在线人数：已确认登录账号按 uid 去重统计。"""
        uids: set[str] = set()
        try:
            keys = self.store.keys()
        except Exception:  # noqa: BLE001
            return 0
        for session_id in keys:
            data = self.store.load(session_id)
            if not isinstance(data, dict) or not data.get("confirmed"):
                continue
            uid = str(data.get("uid") or "").strip()
            uids.add(uid or session_id)
        return len(uids)


# 全局单例
session_manager = SessionManager()


def build_client(session_data: dict[str, Any] | None) -> ChaoxingClientBase:
    """根据会话数据重建客户端（恢复 Cookie）。"""
    settings = get_settings()
    if settings.chaoxing_mock:
        return MockChaoxingClient()
    throttle_key = str((session_data or {}).get("uid") or "anonymous").strip() or "anonymous"
    client = ChaoxingClient(throttle_key=throttle_key)
    if session_data:
        import_cookies(client._client, session_data.get("cookies", []))
    return client
