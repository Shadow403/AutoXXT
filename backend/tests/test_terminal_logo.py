"""终端启动字符 LOGO：与项目根 scripts/terminal-logo.txt 共用纯 ASCII 字符画。"""
from __future__ import annotations

from app.utils.terminal_logo import build_startup_banner, logo_art


def test_terminal_logo_is_pure_ascii_and_readable() -> None:
    art = logo_art()
    assert len(art.splitlines()) == 5
    assert art.isascii()
    # 纯 ASCII 字符画不依赖中文/Emoji 字体，避免终端缺字方框
    assert all(ch in art for ch in ["_", "/", "\\", "|"])
    assert "AUTOXXT" not in art  # 字母用字符画组成，而非直接写名称


def test_backend_banner_contains_logo_version_and_urls() -> None:
    banner = build_startup_banner(
        "backend",
        name="AUTOXXT",
        subtitle="AI 作业工作台",
        version="20261216.101.001",
        port=8000,
        color=False,
    )
    assert logo_art() in banner
    assert "AUTOXXT" in banner and "AI 作业工作台" in banner
    assert "v20261216.101.001" in banner
    assert "http://127.0.0.1:8000/" in banner
    assert "http://127.0.0.1:8000/api/docs" in banner
    assert "\x1b[" not in banner


def test_frontend_banner_contains_web_and_proxy_urls() -> None:
    banner = build_startup_banner(
        "frontend",
        version="20261216.101.001",
        port=8000,
        color=True,
    )
    assert logo_art() in banner
    assert "前端 · Vue3 + Vite" in banner
    assert "http://127.0.0.1:5173/" in banner
    assert "→ http://127.0.0.1:8000/api" in banner
    assert "\x1b[" in banner  # color=True 用于终端 TTY
