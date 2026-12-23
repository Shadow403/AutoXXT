"""应用配置。

基于 pydantic-settings，支持通过环境变量或 backend/.env 覆盖默认值。
"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- 服务 ----
    host: str = "0.0.0.0"
    port: int = 8000
    # ---- 跨域 ----
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # ---- 数据目录 ----
    # 数据目录（附件 / 报告 / 提交文件 / SQLite 数据库），也可用 DATA_DIR 环境变量覆盖
    data_dir: str = "data-os"

    # ---- 数据库 ----
    # 留空默认本地 SQLite：backend/data-os/autoxxt.db
    # MySQL:      mysql+pymysql://user:pass@127.0.0.1:3306/autoxxt?charset=utf8mb4
    # PostgreSQL: postgresql+pg8000://user:pass@127.0.0.1:5432/autoxxt
    # SQLite:     sqlite:///./data-os/autoxxt.db
    database_url: str = ""
    auto_migrate_json: bool = True  # 首次切换到数据库时自动导入旧 data/*.json 数据

    # ---- Redis 可选缓存（数据库仍是主存储；线上可配置） ----
    redis_url: str = ""
    redis_prefix: str = "autoxxt"
    redis_cache_ttl: int = 600

    # ---- 作业模板上传 ----
    template_max_size_mb: int = 30

    # ---- 学习通客户端 ----
    chaoxing_mock: bool = True  # 无真实账号时使用 mock 客户端联调

    # ---- 学生信息（用于生成实验报告 docx 的学号/姓名）----
    # 不在代码中内置真实学号/姓名；留空时由「模拟个人」档案或用户自行配置，必要时也可通过环境变量注入。
    student_id: str = ""
    student_name: str = ""

    # ---- 终端截图渲染 ----
    terminal_font_path: str = "C:/Windows/Fonts/simsun.ttc"

    # ---- 提交开关 ----
    # 真实账号测试阶段默认禁用提交，只做数据采集与 AI 写入；
    # 需要真正提交时设为 true（或环境变量 SUBMIT_ENABLED=true）。
    submit_enabled: bool = False

    # ---- AI 代做 ----
    ai_provider: str = "mock"  # mock | openai_compatible
    ai_api_key: str = ""
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_timeout: float = 120.0
    # 每题作答完成后，保留最终思考/解析内容展示的停顿秒数，再切换到下一题
    question_review_pause_seconds: float = 2.0

    # ---- 出站请求保护（防学习通风控 / AI 限流）----
    # 学习通：单账号最多同时 2 个请求，相邻请求起始至少间隔 0.30s，随机抖动 0~0.15s；
    # 多账号共享全局并发上限，避免同一服务器出口瞬时打满。
    chaoxing_max_concurrency: int = 2
    chaoxing_global_max_concurrency: int = 8
    chaoxing_min_interval_seconds: float = 0.30
    chaoxing_jitter_seconds: float = 0.15
    # GET/HEAD 遇到 429/5xx 的重试次数（POST 提交不自动重试，避免重复提交）
    chaoxing_retry_max_attempts: int = 2
    # AI：多个用户共用同一 API 服务时的全局并发上限（也是每个提供方 key 的并发上限）
    ai_max_concurrency: int = 3
    ai_min_interval_seconds: float = 0.15
    ai_jitter_seconds: float = 0.20
    ai_max_retries: int = 3
    ai_retry_base_delay_seconds: float = 1.0
    ai_retry_max_delay_seconds: float = 20.0

    # ---- 自动提交（默认关闭，需用户审核） ----
    auto_submit_default: bool = False

@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
