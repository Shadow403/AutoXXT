"""聚合路由。"""
from __future__ import annotations

from fastapi import APIRouter

from app.api import assignments, attachments, auth, courses, notices, reports, student, submit, templates, updates, usage

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["认证"])
api_router.include_router(courses.router, prefix="/courses", tags=["课程"])
api_router.include_router(assignments.router, prefix="/assignments", tags=["作业"])
api_router.include_router(templates.router, prefix="/assignments", tags=["作业模板"])
api_router.include_router(assignments.tasks_router, prefix="/tasks", tags=["任务"])
api_router.include_router(notices.router, prefix="/notices", tags=["收件箱"])
api_router.include_router(attachments.router, prefix="/attachments", tags=["附件"])
api_router.include_router(reports.router, prefix="/reports", tags=["报告"])
api_router.include_router(submit.router, prefix="/submit", tags=["提交"])
api_router.include_router(submit.settings_router, prefix="/settings", tags=["设置"])
api_router.include_router(student.router, prefix="/student", tags=["模拟个人"])
api_router.include_router(usage.router, prefix="/usage", tags=["用量统计"])
api_router.include_router(updates.router, prefix="/updates", tags=["更新日志"])
