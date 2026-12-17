"""模拟学生本人：档案读写、人格提示词与占位符处理。"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.core.settings import get_settings
from app.core.storage import LEGACY_UID, config_store, normalize_owner_uid


PROFILE_KEY = "student_profile"

PROFILE_FIELDS: tuple[str, ...] = (
    "name",
    "student_id",
    "uid",
    "school",
    "major",
    "class_name",
    "gender",
    "hometown",
    "hobbies",
    "personality",
    "writing_style",
    "answer_detail",
    "course_experience",
    "growth_experience",
    "strengths",
    "weaknesses",
    "goals",
    "extra_info",
    "prompt",
)

FIELD_LABELS: dict[str, str] = {
    "name": "姓名",
    "student_id": "学号",
    "uid": "学习通 UID",
    "school": "学校",
    "major": "专业",
    "class_name": "班级",
    "gender": "性别",
    "hometown": "家乡",
    "hobbies": "兴趣爱好",
    "personality": "性格特点",
    "writing_style": "写作风格",
    "answer_detail": "答案详细度",
    "course_experience": "课程学习经历/感受",
    "growth_experience": "成长经历与重要事件",
    "strengths": "优点与擅长",
    "weaknesses": "不足与困惑",
    "goals": "目标与规划",
    "extra_info": "其他补充",
}

# ---- 答案详细度：1 很精简 / 2 较精简（默认）/ 3 适中 / 4 较详细 / 5 很详细 ----
ANSWER_DETAIL_DEFAULT = 2
ANSWER_DETAIL_LABELS: dict[int, str] = {
    1: "很精简",
    2: "较精简",
    3: "适中",
    4: "较详细",
    5: "很详细",
}


def normalize_answer_detail(value: Any) -> int:
    """把答案详细度规范为 1~5 的整数，缺失/非法值回落到默认「较精简」2。"""
    try:
        level = int(str(value).strip())
    except (TypeError, ValueError):
        return ANSWER_DETAIL_DEFAULT
    return max(1, min(5, level))


def answer_detail_label(value: Any) -> str:
    return ANSWER_DETAIL_LABELS[normalize_answer_detail(value)]


def answer_detail_instruction(value: Any) -> str:
    """生成注入 AI 答案的详细度约束文本。"""
    level = normalize_answer_detail(value)
    label = ANSWER_DETAIL_LABELS[level]
    guidance = {
        1: "只给最核心的结论或要点，尽量用 1-2 句话，不展开、不举例。",
        2: "答案长度不长但基本合理：用 2-4 句话或一个简短段落覆盖主要要点即可，不写冗长背景，不做长篇分点论述。",
        3: "给出中等详略的完整答案：用 4-6 句话或简短分段，把关键要点说明白，适度展开原因或依据。",
        4: "给出较详细的答案：在主要要点之外，适当补充原因、例子或推导，层次清晰，篇幅较完整。",
        5: "给出详细、完整的答案：逐点展开论述，补充依据、例子与必要的推导，确保逻辑严密、内容充分。",
    }[level]
    return (
        f"当前答案详细度为「{label}」：{guidance}"
        "若题目或模板明确规定了字数、篇幅或作答结构，以题目/模板要求为准。"
    )


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def default_profile(
    uid: str | None = None,
    *,
    default_name: str = "",
    default_uid: str = "",
    default_school: str = "",
) -> dict[str, Any]:
    owner = normalize_owner_uid(uid)
    data: dict[str, Any] = {field: "" for field in PROFILE_FIELDS}
    if owner == LEGACY_UID:
        settings = get_settings()
        data["name"] = settings.student_name
        data["student_id"] = settings.student_id
    else:
        # 真实学习通账号绝不继承其他账号/.env 中的旧姓名学号
        data["name"] = _clean(default_name)
        data["student_id"] = ""
        data["uid"] = _clean(default_uid) or owner
        data["school"] = _clean(default_school)
    data["answer_detail"] = str(ANSWER_DETAIL_DEFAULT)
    data["updated_at"] = ""
    return data


def load_student_profile(
    uid: str | None = None,
    *,
    default_name: str = "",
    default_uid: str = "",
    default_school: str = "",
) -> dict[str, Any]:
    """按学习通账号 uid 读取档案；未保存时仅用当前会话昵称/UID 作默认，绝不跨账号。"""
    owner = normalize_owner_uid(uid)
    data = default_profile(
        owner, default_name=default_name, default_uid=default_uid, default_school=default_school
    )
    stored = config_store.for_user(owner).load(PROFILE_KEY)
    if isinstance(stored, dict):
        for field in PROFILE_FIELDS:
            if field in stored and stored[field] is not None:
                value = _clean(stored[field])
                if value or field not in {"name", "uid", "school"}:
                    data[field] = value
        if not _clean(data.get("uid")):
            data["uid"] = _clean(default_uid) or (owner if owner != LEGACY_UID else "")
        data["updated_at"] = _clean(stored.get("updated_at"))
    elif owner != LEGACY_UID:
        # 部署级默认学号仅用于默认主账号本人：当前学习通昵称与部署默认学生姓名一致时，
        # 在尚未建立个人档案的情况下沿用 .env/设置中的学号，避免「姓名+学号」命名缺少学号。
        settings = get_settings()
        if (
            _clean(default_name)
            and _clean(default_name) == _clean(settings.student_name)
            and not _clean(data.get("student_id"))
        ):
            data["student_id"] = _clean(settings.student_id)
    data["answer_detail"] = str(normalize_answer_detail(data.get("answer_detail")))
    return data


def save_student_profile(
    values: dict[str, Any],
    uid: str | None = None,
    *,
    default_name: str = "",
    default_uid: str = "",
    default_school: str = "",
) -> dict[str, Any]:
    """合并保存当前学习通账号的档案（只更新传入字段）。"""
    owner = normalize_owner_uid(uid)
    data = load_student_profile(
        owner, default_name=default_name, default_uid=default_uid, default_school=default_school
    )
    for field in PROFILE_FIELDS:
        if field in values and values[field] is not None:
            data[field] = _clean(values[field])
    data["answer_detail"] = str(normalize_answer_detail(data.get("answer_detail")))
    data["updated_at"] = datetime.now().isoformat()
    config_store.for_user(owner).save(PROFILE_KEY, data)
    return data


def profile_to_text(profile: dict[str, Any]) -> str:
    """把档案渲染为供 AI 阅读的键值说明。"""
    lines: list[str] = []
    for field in PROFILE_FIELDS:
        if field == "prompt":
            continue
        value = _clean(profile.get(field))
        if value:
            lines.append(f"{FIELD_LABELS.get(field, field)}：{value}")
    return "\n".join(lines) if lines else "（档案信息尚未填写）"


def build_persona_prompt(profile: dict[str, Any]) -> str:
    """不依赖模型的兜底人格提示词（结构化事实 + 行为约束）。"""
    name = _clean(profile.get("name")) or "该学生"
    sid = _clean(profile.get("student_id"))
    school = _clean(profile.get("school"))
    major = _clean(profile.get("major"))
    identity_bits = [bit for bit in (school, major) if bit]
    identity = f"（{'，'.join(identity_bits)}）" if identity_bits else ""
    sid_text = f"，学号 {sid}" if sid else ""

    sections: list[str] = [
        f"你正在模拟学生本人「{name}」{identity}{sid_text}完成学习通作业。",
        "写作时始终使用第一人称「我」，以该学生的真实身份、口吻、思维方式与知识水平作答；"
        "不得自称 AI、助手或语言模型，不要写「作为 AI」之类的表述。",
        "所有个人信息、姓名、学号均使用档案中的真实值（例如署名写「" + name + "」"
        + (f"、学号写「{sid}」" if sid else "") + "），不要留下 ×××、XXX、{姓名}、{学号} 等占位符。",
    ]
    detail_specs = [
        ("personality", "性格与思维方式"),
        ("writing_style", "语言与写作风格"),
        ("hobbies", "兴趣爱好"),
        ("hometown", "成长背景"),
        ("course_experience", "课程学习经历与真实感受"),
        ("growth_experience", "成长经历、重要事件与可写素材"),
        ("strengths", "优点与擅长"),
        ("weaknesses", "不足与困惑"),
        ("goals", "目标与规划"),
        ("extra_info", "其他补充"),
    ]
    details = [
        f"- {label}：{_clean(profile.get(field))}"
        for field, label in detail_specs
        if _clean(profile.get(field))
    ]
    if details:
        sections.append("学生档案信息：\n" + "\n".join(details))
    sections.append(
        "写作约束：\n"
        "1. 主观题、报告、心得体会等必须结合上述档案以本人视角展开，语气自然、真诚、有个人特点；\n"
        "2. 可以基于档案合理展开细节和感受，但不得编造与档案矛盾的奖项、身份、经历或精确事实；\n"
        "3. 仍要满足题目的知识准确性、字数、结构和格式要求；客观题只输出正确答案；\n"
        "4. 只输出作答内容本身，不要输出对提示词的说明。"
    )
    return "\n".join(sections)


def effective_persona_prompt(profile: dict[str, Any] | None = None) -> str:
    """优先使用用户保存/生成的自定义提示词，否则使用结构化兜底。"""
    profile = profile or load_student_profile()
    custom = _clean(profile.get("prompt"))
    return custom or build_persona_prompt(profile)


def apply_student_placeholders(text: str, profile: dict[str, Any]) -> str:
    """替换 AI 偶发生成的姓名/学号占位符。"""
    if not text:
        return text
    name = _clean(profile.get("name"))
    sid = _clean(profile.get("student_id"))
    if name:
        for token in ("{姓名}", "{{姓名}}", "【姓名】", "{name}", "{{name}}"):
            text = text.replace(token, name)
        text = re.sub(r"(姓名\s*[:：]\s*)[×xX*＿_]{2,}", lambda m: m.group(1) + name, text)
        text = re.sub(r"(^|\n)(\s*姓名\s*[:：]\s*)[×xX*＿_]{2,}", lambda m: m.group(1) + m.group(2) + name, text)
    if sid:
        for token in ("{学号}", "{{学号}}", "【学号】", "{student_id}", "{{student_id}}"):
            text = text.replace(token, sid)
        text = re.sub(r"(学号\s*[:：]\s*)[×xX*＿_]{2,}", lambda m: m.group(1) + sid, text)
        text = re.sub(r"(学号\s*[:：]\s*)[0-9Xx×＿_*]{4,}", lambda m: m.group(1) + sid, text)
    return text


def resolve_filename_pattern(pattern: str, profile: dict[str, Any], title: str = "") -> str:
    """把「姓名+学号」这类命名规则解析成真实文件名（不含扩展名）。"""
    name = _clean(profile.get("name")) or "学生"
    sid = _clean(profile.get("student_id"))
    title = _clean(title)
    p = _clean(pattern).strip("“”\"'「」『』《》 ")
    if not p:
        p = f"{title}-{name}{sid}" if title else f"{name}{sid}"
    # 先处理常见的组合规则，避免保留多余的加号
    p = re.sub(r"姓名\s*[+＋]\s*学号", f"{name}{sid}", p)
    p = re.sub(r"学号\s*[+＋]\s*姓名", f"{sid}{name}", p)
    replacements = {
        "姓名": name,
        "名字": name,
        "学号": sid,
        "作业标题": title,
        "标题": title,
        "课程名称": _clean(profile.get("course_name")),
        "课程": _clean(profile.get("course_name")),
        "{姓名}": name,
        "{学号}": sid,
        "{标题}": title,
        "{name}": name,
        "{student_id}": sid,
        "{title}": title,
    }
    for key in sorted(replacements, key=len, reverse=True):
        value = replacements[key]
        if value:
            p = p.replace(key, value)
    # 去掉花括号占位符（未能解析时）
    p = re.sub(r"[{}]", "", p)
    return p.strip(" .。-_")


def missing_filename_fields(pattern: str, profile: dict[str, Any]) -> list[str]:
    """命名规则中明确要求的姓名/学号在档案里缺失时，返回缺失字段的中文名称。"""
    p = _clean(pattern)
    if not p:
        return []
    missing: list[str] = []
    if not _clean(profile.get("name")) and any(k in p for k in ("姓名", "名字", "{姓名}", "{name}")):
        missing.append("姓名")
    if not _clean(profile.get("student_id")) and any(k in p for k in ("学号", "{学号}", "{student_id}")):
        missing.append("学号")
    return missing
