"""认证接口：二维码登录 / 密码登录 / 个人信息。"""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app.api.deps import require_confirmed
from app.models.schemas import (
    LoginResult,
    PasswordLoginRequest,
    Profile,
    QrLoginResponse,
    QrStatus,
    QrStatusResponse,
    RestoreLoginRequest,
)
from app.services.session import build_client, session_manager

router = APIRouter()

# 近期已向学习通校验过资料的会话，切换账号时可直接复用校验结果，避免每次切换都远程往返
_RESTORE_VERIFY_TTL_SECONDS = 600


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


@router.post("/qr/create", response_model=QrLoginResponse)
async def create_qr() -> QrLoginResponse:
    session_id = session_manager.new_session_id()
    client = build_client(None)
    try:
        result = await client.create_qr(session_id)
    finally:
        await _close(client)

    # 持久化 uuid / enc 及登录页 Cookie，供后续轮询使用
    cookies: list[dict] = []
    if hasattr(client, "_client"):
        from app.services.chaoxing import export_cookies

        cookies = export_cookies(client._client)  # type: ignore[attr-defined]
    session_manager.save_qr(session_id, result.uuid, result.enc, cookies)
    return result


@router.post("/qr/status", response_model=QrStatusResponse)
async def qr_status(payload: dict[str, str]) -> QrStatusResponse:
    session_id = str(payload.get("session_id", "") or "").strip()
    if not session_id:
        raise HTTPException(status_code=400, detail="缺少 session_id 参数")
    data = session_manager.get(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="会话不存在")

    client = build_client(data)
    try:
        result = await client.poll_qr(data.get("uuid", ""), data.get("enc", ""))
    finally:
        await _close(client)

    status = result.get("status")
    if status == QrStatus.CONFIRMED:
        uid = result.get("uid", "") or "unknown"
        nickname = result.get("nickname", "") or "学习通用户"
        session_manager.confirm(session_id, uid, nickname, result.get("cookies", []))
        return QrStatusResponse(
            status=QrStatus.CONFIRMED,
            message="登录成功",
            uid=uid,
            nickname=nickname,
            token=session_id,
        )
    if status == QrStatus.SCANNED:
        return QrStatusResponse(
            status=QrStatus.SCANNED,
            message="已扫码，请在手机上确认",
            nickname=result.get("nickname"),
            uid=result.get("uid"),
        )
    return QrStatusResponse(status=QrStatus.WAITING, message="等待扫码")


@router.post("/password", response_model=LoginResult)
async def password_login(req: PasswordLoginRequest) -> LoginResult:
    session_id = session_manager.new_session_id()
    client = build_client(None)
    try:
        result = await client.login_password(req.username, req.password)
    finally:
        await _close(client)

    if not result.get("ok"):
        raise HTTPException(status_code=401, detail=result.get("message", "登录失败"))

    profile = result["profile"]
    session_manager.save_password(
        session_id,
        profile.get("uid", ""),
        profile.get("nickname", ""),
        result.get("cookies", []),
    )
    school = str(profile.get("school") or "").strip()
    avatar = str(profile.get("avatar") or "").strip()
    sd = session_manager.get(session_id) or {}
    if school:
        sd["school"] = school
    if avatar:
        sd["avatar"] = avatar
    sd["profile_verified_at"] = time.time()
    session_manager.store.save(session_id, sd)
    return LoginResult(
        token=session_id,
        uid=profile.get("uid", ""),
        nickname=profile.get("nickname", ""),
        school=school,
        avatar=avatar,
    )


@router.post("/restore", response_model=LoginResult)
async def restore_login(req: RestoreLoginRequest) -> LoginResult:
    """历史账号快捷登录/切换：校验服务端 token 与学习通 Cookie 仍有效后恢复会话。"""
    token = str(req.token or "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="登录凭证不存在或已过期，请重新登录")
    data = session_manager.get(token)
    if not data or not data.get("confirmed"):
        raise HTTPException(status_code=401, detail="登录凭证不存在或已过期，请重新登录")
    old_nickname = str(data.get("nickname") or "").strip()
    verified_at = float(data.get("profile_verified_at") or 0)
    cache_fresh = (
        verified_at > 0
        and time.time() - verified_at < _RESTORE_VERIFY_TTL_SECONDS
        and bool(data.get("uid"))
        and old_nickname not in {"", "学习通用户"}
    )
    if cache_fresh:
        fresh = {
            "uid": data.get("uid"),
            "nickname": data.get("nickname"),
            "school": data.get("school"),
            "avatar": data.get("avatar"),
        }
    else:
        client = build_client(data)
        try:
            try:
                fresh = await client.get_profile()
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=401, detail="学习通登录凭证已过期，请重新登录") from exc
        finally:
            await _close(client)
        data["profile_verified_at"] = time.time()
    nickname = str(fresh.get("nickname") or "").strip()
    school = str(fresh.get("school") or "").strip()
    avatar = str(fresh.get("avatar") or data.get("avatar") or "").strip()
    uid = str(fresh.get("uid") or data.get("uid") or "").strip()
    # 真实学习通 Cookie 失效时页面会回到登录页：无昵称/无学校，只剩 UID cookie；
    # 若原会话有真实昵称而现在只剩默认“学习通用户”，判定凭证过期（不删除历史记录由前端处理）。
    client_name = "cached" if cache_fresh else client.__class__.__name__
    if (
        client_name != "MockChaoxingClient"
        and nickname in {"", "学习通用户"}
        and not school
        and old_nickname not in {"", "学习通用户"}
    ):
        raise HTTPException(status_code=401, detail="学习通登录凭证已过期，请重新登录")
    if not uid or (not nickname and not old_nickname):
        raise HTTPException(status_code=401, detail="学习通登录凭证已过期，请重新登录")
    data.update(
        {
            "uid": uid,
            "nickname": nickname or old_nickname or "学习通用户",
            "school": school or str(data.get("school") or ""),
            "avatar": avatar,
        }
    )
    session_manager.store.save(token, data)
    return LoginResult(
        token=token,
        uid=uid,
        nickname=str(data.get("nickname") or "学习通用户"),
        school=str(data.get("school") or ""),
        avatar=avatar,
    )


@router.get("/profile", response_model=Profile)
async def profile(token: str = Depends(require_confirmed)) -> Profile:
    data = session_manager.get(token) or {}
    # 实时从学习通拉取真实昵称（避免登录时缓存到加密 token 的旧值）
    client = build_client(data)
    try:
        fresh = await client.get_profile()
    finally:
        await _close(client)
    nickname = fresh.get("nickname") or data.get("nickname", "")
    uid = fresh.get("uid") or data.get("uid", "")
    school = str(fresh.get("school") or data.get("school") or "")
    avatar = str(fresh.get("avatar") or data.get("avatar") or "")
    if (nickname and nickname != data.get("nickname")) or (
        school and school != data.get("school")
    ) or (avatar and avatar != data.get("avatar")):
        data["nickname"] = nickname
        data["uid"] = uid
        data["school"] = school
        data["avatar"] = avatar
    data["profile_verified_at"] = time.time()
    session_manager.store.save(token, data)
    return Profile(
        uid=uid,
        nickname=nickname or "学习通用户",
        token=token,
        school=school,
        avatar=avatar,
    )


@router.get("/avatar")
async def avatar_proxy(token: str = Depends(require_confirmed)) -> Response:
    """代理获取当前账号的学习通头像。

    学习通头像图片 CDN 会校验 Referer，浏览器直接引用会被拒绝；这里由后端带上
    学习通来源页 Referer 拉取图片字节并返回给前端。
    """
    data = session_manager.get(token) or {}
    avatar_url = str(data.get("avatar") or "").strip()
    uid = str(data.get("uid") or "").strip()
    if not avatar_url and uid:
        avatar_url = f"https://photo.chaoxing.com/p/{uid}_100"
    if not avatar_url:
        raise HTTPException(status_code=404, detail="当前账号暂无头像")
    parts = urlsplit(avatar_url)
    if (
        parts.scheme != "https"
        or parts.hostname != "photo.chaoxing.com"
        or not parts.path.startswith("/p/")
    ):
        raise HTTPException(status_code=404, detail="头像地址不可用")
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=15.0,
            headers={
                "Referer": "https://i.chaoxing.com/",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                ),
            },
        ) as client:
            resp = await client.get(avatar_url)
        content_type = str(resp.headers.get("content-type") or "").lower()
        if resp.status_code != 200 or not content_type.startswith("image/"):
            raise HTTPException(status_code=404, detail="头像图片获取失败")
        return Response(
            content=resp.content,
            media_type=content_type.split(";")[0],
            headers={"Cache-Control": "private, max-age=300"},
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="头像服务暂时不可用") from exc
