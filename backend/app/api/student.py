"""模拟学生本人：档案读写、学习通信息同步、AI 提示词生成。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import require_confirmed
from app.core.storage import normalize_owner_uid
from app.models.schemas import StudentProfile, StudentProfileUpdate
from app.services.ai_worker import get_provider
from app.services.session import build_client, session_manager
from app.services.student_profile import (
    build_persona_prompt,
    load_student_profile,
    profile_to_text,
    save_student_profile,
)
from app.services.token_usage import usage_scope
from app.utils.logger import logger

router = APIRouter()


def _profile_scope(token: str) -> tuple[str, dict[str, str]]:
    data = session_manager.get(token) or {}
    uid = normalize_owner_uid(data.get("uid") or token)
    defaults = {
        "default_name": str(data.get("nickname") or "").strip(),
        "default_uid": str(data.get("uid") or "").strip(),
        "default_school": str(data.get("school") or "").strip(),
    }
    return uid, defaults


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


@router.get("", response_model=StudentProfile)
async def get_student_profile(token: str = Depends(require_confirmed)) -> StudentProfile:
    uid, defaults = _profile_scope(token)
    return StudentProfile(**load_student_profile(uid, **defaults))


@router.put("", response_model=StudentProfile)
async def update_student_profile(
    body: StudentProfileUpdate,
    token: str = Depends(require_confirmed),
) -> StudentProfile:
    values = body.model_dump(exclude_none=True)
    uid, defaults = _profile_scope(token)
    profile = save_student_profile(values, uid, **defaults)
    # 若用户清空了自定义提示词，则以结构化档案生成一个兜底提示词
    if "prompt" in values and not str(values.get("prompt") or "").strip():
        profile = save_student_profile({"prompt": build_persona_prompt(profile)}, uid, **defaults)
    return StudentProfile(**profile)


@router.post("/generate-prompt", response_model=StudentProfile)
async def generate_student_prompt(
    token: str = Depends(require_confirmed),
) -> StudentProfile:
    """让 AI 根据档案生成更自然、可复用的「模拟个人」提示词。"""
    uid, defaults = _profile_scope(token)
    profile = load_student_profile(uid, **defaults)
    provider = get_provider()
    if provider.name == "mock":
        prompt = build_persona_prompt(profile)
    else:
        try:
            with usage_scope(uid, "persona_prompt"):
                prompt = await provider.generate_persona_prompt(profile_to_text(profile))
        except Exception as exc:  # noqa: BLE001
            logger.warning("AI 生成学生提示词失败，使用结构化兜底：{}", exc)
            prompt = build_persona_prompt(profile)
    prompt = (prompt or "").strip() or build_persona_prompt(profile)
    profile = save_student_profile({"prompt": prompt}, uid, **defaults)
    return StudentProfile(**profile)


@router.post("/sync", response_model=StudentProfile)
async def sync_student_from_chaoxing(
    token: str = Depends(require_confirmed),
) -> StudentProfile:
    """从当前已登录的学习通会话同步姓名、学校、UID，保留已录入的其余档案。"""
    session_data = session_manager.get(token) or {}
    uid, defaults = _profile_scope(token)
    client = build_client(session_data)
    try:
        fresh = await client.get_profile()
    finally:
        await _close(client)

    updates: dict[str, Any] = {}
    nickname = str(fresh.get("nickname") or "").strip()
    if nickname and nickname != "学习通用户":
        updates["name"] = nickname
    uid = str(fresh.get("uid") or session_data.get("uid") or "").strip()
    if uid:
        updates["uid"] = uid
    school = str(fresh.get("school") or "").strip()
    if school:
        updates["school"] = school

    profile = save_student_profile(updates, uid, **defaults)
    # 用户还没自定义提示词时，同步后自动生成一个与最新档案一致的兜底提示词
    if not str(profile.get("prompt") or "").strip():
        profile = save_student_profile({"prompt": build_persona_prompt(profile)}, uid, **defaults)
    return StudentProfile(**profile)
