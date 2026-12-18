"""FastAPI 应用入口。

启动：
    poetry run uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_oauth2_redirect_html
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.branding import get_branding
from app.core.errors import setup_exception_handlers
from app.core.openapi import install_openapi
from app.core.response import ApiEnvelopeMiddleware
from app.core.settings import get_settings
from app.core.version import get_version
from app.models.schemas import AppInfo, ServerStatus
from app.services.qr_pool import start_qr_pool, stop_qr_pool
from app.services.ai_worker import resume_interrupted_tasks
from app.services.session import session_manager
from app.utils.logger import logger
from app.utils.terminal_logo import print_startup_logo


DOCS_STATIC_DIR = Path(__file__).resolve().parents[1] / "static" / "docs"

_SERVER_STARTED_AT = datetime.now().astimezone()
_SERVER_STARTED_MONOTONIC = time.monotonic()


def _format_uptime(seconds: int) -> str:
    """把运行秒数转为 00:02:03 或 1天 02:03:04 的可读格式。"""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    clock = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{days}天 {clock}" if days else clock


def create_app() -> FastAPI:
    settings = get_settings()
    branding = get_branding()

    @asynccontextmanager
    async def _lifespan(_: FastAPI):
        # 启动时在终端打印项目字符 LOGO（纯 ASCII，兼容 Windows/PTY）
        print_startup_logo(
            "backend",
            name=branding["name"],
            subtitle=branding["subtitle"],
            version=branding["version"],
            port=settings.port,
        )
        try:
            resumed = await resume_interrupted_tasks()
            if resumed:
                logger.info("服务重启后已自动恢复 {} 个中断任务", resumed)
        except Exception as exc:  # noqa: BLE001
            logger.warning("恢复中断任务失败：{}", exc)
        try:
            await start_qr_pool()
        except Exception as exc:  # noqa: BLE001
            logger.warning("启动登录二维码预热池失败：{}", exc)
        try:
            yield
        finally:
            await stop_qr_pool()

    app = FastAPI(
        title=branding["name"],
        version=branding["version"],
        description=branding["description"],
        lifespan=_lifespan,
        # OpenAPI 文档：/api/openapi schema、/api/docs Swagger UI、/api/redoc ReDoc
        # /api/docs 与 /api/redoc 使用静态目录 backend/static/docs 中的自定义页面（默认暗色，支持切换）
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(ApiEnvelopeMiddleware)

    app.include_router(api_router, prefix="/api")
    setup_exception_handlers(app)
    install_openapi(app)

    # 自定义文档的 CSS / JS / HTML 全部放在 backend/static/docs，静态资源由此挂载提供服务
    app.mount("/api/docs/static", StaticFiles(directory=str(DOCS_STATIC_DIR)), name="docs-static")

    @app.get("/api/docs", include_in_schema=False)
    async def custom_swagger_ui_html() -> FileResponse:
        return FileResponse(
            DOCS_STATIC_DIR / "swagger.html",
            media_type="text/html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/api/docs/oauth2-redirect", include_in_schema=False)
    async def swagger_ui_redirect():
        # 该函数在新版 FastAPI 中已返回 HTMLResponse，不能再包一层 HTMLResponse
        return get_swagger_ui_oauth2_redirect_html()

    @app.get("/api/redoc", include_in_schema=False)
    async def custom_redoc_html() -> FileResponse:
        return FileResponse(
            DOCS_STATIC_DIR / "redoc.html",
            media_type="text/html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get(
        "/api/app-info",
        tags=["meta"],
        response_model=AppInfo,
        summary="应用品牌信息",
        description="返回前端显示名称、副标题、描述、版本和 favicon 地址，供主界面与 API 文档动态读取。",
    )
    async def app_info() -> AppInfo:
        return AppInfo(**get_branding())

    @app.get(
        "/api/status",
        tags=["meta"],
        response_model=ServerStatus,
        summary="服务器状态",
        description=(
            "统一状态接口：返回服务状态、在线人数、"
            "运行时间、版本号、启动时间与服务器当前时间。"
        ),
    )
    async def server_status() -> ServerStatus:
        now = datetime.now().astimezone()
        uptime_seconds = max(0, int(time.monotonic() - _SERVER_STARTED_MONOTONIC))
        return ServerStatus(
            status="ok",
            version=get_version(),
            online_users=session_manager.online_user_count(),
            uptime_seconds=uptime_seconds,
            uptime=_format_uptime(uptime_seconds),
            started_at=_SERVER_STARTED_AT,
            server_time=now,
        )

    return app


app = create_app()
