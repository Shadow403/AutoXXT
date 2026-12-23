"""Pydantic 数据模型（API 请求 / 响应与业务实体）。"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ============================== 服务器状态 ==============================

class ServerStatus(BaseModel):
    """合并后的服务器状态（原 /health 与 /api/version 合并为 /api/status）。"""

    status: str = "ok"                 # 服务健康状态
    version: str                       # 应用版本号
    online_users: int = 0              # 在线人数（已确认登录账号按 uid 去重）
    uptime_seconds: int = 0            # 运行时间（秒）
    uptime: str = "00:00:00"           # 运行时间（易读格式）
    started_at: datetime               # 服务启动时间
    server_time: datetime              # 服务器当前时间


class AppInfo(BaseModel):
    """应用品牌信息（来自 backend/.env 的 APP_* 环境变量 + VERSION 文件）。"""

    name: str                          # 应用显示名称（浏览器标题、侧栏、文档等）
    subtitle: str = ""                 # 副标题 / 标语
    description: str = ""              # 应用描述
    version: str                       # 当前版本（VERSION 文件）
    favicon: str                       # 主前端 favicon 地址
    docs_favicon: str                  # API 文档 favicon 地址


# ============================== 登录 ==============================

class QrLoginResponse(BaseModel):
    """二维码登录初始化结果。"""

    session_id: str
    uuid: str
    enc: str = ""  # 轮询状态所需的加密参数（部分登录流程需要）
    qr_image: str  # base64 data URL（可直接用于 <img src>）
    expire_seconds: int = 120


class QrStatus(str, Enum):
    WAITING = "waiting"        # 等待扫码
    SCANNED = "scanned"        # 已扫码，待确认
    CONFIRMED = "confirmed"    # 已确认，登录成功
    EXPIRED = "expired"        # 二维码过期
    CANCELLED = "cancelled"    # 用户取消


class QrStatusResponse(BaseModel):
    status: QrStatus
    message: str = ""
    nickname: str | None = None
    uid: str | None = None
    token: str | None = None  # 确认成功后返回会话 token


class PasswordLoginRequest(BaseModel):
    username: str
    password: str


class LoginResult(BaseModel):
    token: str
    uid: str
    nickname: str
    school: str = ""
    avatar: str = ""


class RestoreLoginRequest(BaseModel):
    """同一浏览器历史账号免扫码恢复登录：提交服务端仍保存的会话 token。"""

    token: str


class TokenUsageStats(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0
    estimated_calls: int = 0


class TokenUsageDaily(TokenUsageStats):
    date: str


class TokenUsageSummary(BaseModel):
    total: TokenUsageStats
    today: TokenUsageStats
    by_scene: dict[str, TokenUsageStats] = {}
    by_model: dict[str, TokenUsageStats] = {}
    daily: list[TokenUsageDaily] = []
    tracking_since: str = ""
    updated_at: str = ""


class Profile(BaseModel):
    uid: str
    nickname: str
    token: str
    school: str = ""
    avatar: str = ""


# ============================== 课程 / 作业 ==============================

class Course(BaseModel):
    course_id: str
    name: str
    teacher: str = ""
    class_id: str = ""
    cover: str = ""


class Question(BaseModel):
    index: int
    qtype: str = "single"          # single/multi/judge/fill/short
    title: str
    options: list[str] = Field(default_factory=list)
    answer: str | None = None      # AI 作答结果
    reason: str = ""               # AI 给出的简略解答原因（作答完成后展示）
    thinking: str = ""             # AI 完整思考过程（与答案一起持久化，作答完成后保留展示）
    confidence: float | None = None


class Assignment(BaseModel):
    assignment_id: str
    course_id: str
    course_name: str = ""
    title: str
    status: str = "未提交"          # 学习通侧状态描述
    deadline: str | None = None
    created_at: str = ""            # 作业创建/发布时间（从收件箱通知反查）
    url: str = ""
    questions: list[Question] = Field(default_factory=list)
    attachments: list[WorkAttachment] = Field(default_factory=list)


class WorkAttachment(BaseModel):
    """作业附件（文件）。"""

    name: str = ""
    filetype: str = ""
    objectid: str = ""


class TemplateInfo(BaseModel):
    """学生上传的作业模板/示例文件（完整文件与抽取文本保存在数据库）。"""

    template_id: str
    assignment_id: str
    filename: str
    content_type: str = "application/octet-stream"
    size: int = 0
    extracted_text: str = ""
    role: str = "template"  # template=模板 / example=示例 / reference=参考资料
    source_objectid: str = ""  # 来源学习通附件 id（上传的资料为空）
    created_at: datetime


class AttachmentToTemplateRequest(BaseModel):
    """把学习通附件加入资料库（可选作为模板/示例/参考资料）。"""

    objectid: str
    filename: str = ""
    role: str = "reference"  # template | example | reference


class TemplateRoleUpdate(BaseModel):
    """修改已有资料的用途（模板 / 示例 / 参考资料）。"""

    role: str


class WorkDetail(BaseModel):
    """作业详情（题目列表 + 附件文件）。"""

    assignment_id: str
    title: str
    course_name: str = ""
    questions: list[Question] = Field(default_factory=list)
    attachments: list[WorkAttachment] = Field(default_factory=list)


# ============================== 任务 / 审核 ==============================

class TaskStatus(str, Enum):
    PENDING = "pending"            # 排队中
    RUNNING = "running"            # AI 代做中
    DONE = "done"                  # 完成，等待审核
    APPROVED = "approved"          # 审核通过（待提交）
    SUBMITTING = "submitting"      # 提交中
    SUBMITTED = "submitted"        # 已提交
    FAILED = "failed"              # 失败


class SubmissionFile(BaseModel):
    """按作业提交形式要求生成的交付文件。"""

    format: str = ""
    filename: str = ""
    path: str = ""
    size: int = 0
    mime: str = ""
    title: str = ""
    source: str = ""            # ai_tool / fallback / generated_docx
    tool_call_id: str = ""
    created_at: str = ""


class TaskInfo(BaseModel):
    task_id: str
    assignment_id: str
    assignment_title: str
    course_name: str
    status: TaskStatus
    auto_submit: bool
    total_questions: int = 0          # 作业总题数（用于实时进度展示）
    answers: list[Question] = Field(default_factory=list)
    report_id: str | None = None
    error: str | None = None
    progress: dict[str, Any] = Field(default_factory=dict)  # 实时进度
    required_formats: list[str] = Field(default_factory=list)  # 题目要求的提交格式（提前告知前端）
    submission_requirement: str = ""   # AI 对提交形式要求的理解
    submission_files: list[SubmissionFile] = Field(default_factory=list)  # 按提交要求生成的文件
    created_at: datetime
    updated_at: datetime


class RunTaskRequest(BaseModel):
    assignment_id: str
    auto_submit: bool | None = None  # None 时取全局开关


class ReviewRequest(BaseModel):
    """审核操作：approve 通过提交 / reject 驳回重做。"""

    action: str  # approve | reject


# ============================== 设置 ==============================

class SettingsUpdate(BaseModel):
    auto_submit: bool


class SettingsInfo(BaseModel):
    auto_submit: bool
    ai_provider: str
    ai_model: str
    ai_base_url: str = ""
    ai_api_key_configured: bool = False
    ai_configured: bool = False
    ai_service_name: str = ""
    ai_model_label: str = ""
    ai_protocol_label: str = ""
    version: str


# ============================== 模拟学生本人 ==============================

class StudentProfile(BaseModel):
    """学生本人档案：既用于生成答题人格提示词，也供 AI 工具读取。"""

    name: str = ""
    student_id: str = ""
    uid: str = ""
    school: str = ""
    major: str = ""
    class_name: str = ""
    gender: str = ""
    hometown: str = ""
    hobbies: str = ""
    personality: str = ""
    writing_style: str = ""
    answer_detail: int = 2
    course_experience: str = ""
    growth_experience: str = ""
    strengths: str = ""
    weaknesses: str = ""
    goals: str = ""
    extra_info: str = ""
    prompt: str = ""
    updated_at: str = ""


class StudentProfileUpdate(BaseModel):
    """保存学生档案时允许提交的字段（全部可选）。"""

    name: str | None = None
    student_id: str | None = None
    uid: str | None = None
    school: str | None = None
    major: str | None = None
    class_name: str | None = None
    gender: str | None = None
    hometown: str | None = None
    hobbies: str | None = None
    personality: str | None = None
    writing_style: str | None = None
    answer_detail: int | None = None
    course_experience: str | None = None
    growth_experience: str | None = None
    strengths: str | None = None
    weaknesses: str | None = None
    goals: str | None = None
    extra_info: str | None = None
    prompt: str | None = None


# ============================== 报告 ==============================

class ReportMeta(BaseModel):
    report_id: str
    task_id: str
    assignment_id: str
    assignment_title: str
    course_name: str
    created_at: datetime
    score: int | None = None
    total: int | None = None
    docx_path: str = ""             # 是否含生成的 docx（数据总览统计用）
    submission_formats: list[str] = Field(default_factory=list)


class ReportDetail(BaseModel):
    report_id: str
    task_id: str
    assignment_id: str
    assignment_title: str
    course_name: str
    created_at: datetime
    summary: dict[str, Any] = Field(default_factory=dict)
    answers: list[Question] = Field(default_factory=list)
    markdown: str = ""
    docx_path: str = ""             # 生成的实验报告 docx 路径（文件型作业）
    source_docx_path: str = ""      # 原始模板 docx 路径（用于对比预览）
    submission_requirement: str = ""  # AI 理解的提交形式要求
    submission_files: list[SubmissionFile] = Field(default_factory=list)


# ============================== 收件箱通知 ==============================

class NoticeKind(str, Enum):
    """通知归类（面向自动化处理）。"""

    FILE = "file"        # 文件型作业：带附件，按文件要求完成
    ONLINE = "online"    # 在线答题：有答题链接，答完提交
    OTHER = "other"      # 其他：通知/签到/讨论等，非作业


class NoticeAttachment(BaseModel):
    name: str = ""
    url: str = ""


class Notice(BaseModel):
    notice_id: str
    kind: NoticeKind = NoticeKind.OTHER
    is_exam: bool = False          # 学习通考试类在线答题（区别于普通在线作业）
    raw_type: str = ""            # 学习通原始 type 字段
    type_name: str = ""           # 类型中文名（作业/考试/通知…）
    title: str = ""
    content: str = ""
    creator: str = ""
    course_name: str = ""
    complete_time: str = ""
    is_read: bool = False
    url: str = ""                 # 业务页面链接（在线答题等）
    work_id: str = ""             # 关联的作业/考试 ID
    publish_time: str = ""        # 作业创建/发布时间（startTime 或 insertTime）
    attachments: list[NoticeAttachment] = Field(default_factory=list)
    # ---- 收件中心辅助字段（服务端动态计算，不改变学习通原始数据）----
    assignment_id: str = ""       # 匹配到的「作业列表」作业 ID
    assignment_status: str = ""   # 作业列表中的对应状态（已完成/待批阅/未提交…）
    assignment_deadline: str = "" # 作业截止时间
    exam_start_time: str = ""     # 考试开始时间（原始字段，可为空）
    exam_end_time: str = ""       # 考试结束时间（原始字段，可为空）
    exam_state: str = ""          # ready / not_started / mobile_only / unavailable / ended
    exam_message: str = ""        # 考试可作答性或限制提示


class RunNoticeRequest(BaseModel):
    auto_submit: bool | None = None  # None 时取全局开关
