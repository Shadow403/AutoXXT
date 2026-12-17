"""终端启动字符 LOGO。

后端启动（uvicorn lifespan）和前端 Vite 配置共用 ``scripts/terminal-logo.txt``
中的纯 ASCII 字符画，避免不同终端/字体缺字。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _project_root() -> Path:
    # backend/app/utils/terminal_logo.py -> parents[3] = 项目根目录
    return Path(__file__).resolve().parents[3]


def logo_art() -> str:
    path = _project_root() / "scripts" / "terminal-logo.txt"
    try:
        return path.read_text(encoding="utf-8").strip("\r\n")
    except OSError:
        return "AUTOXXT"


def _color(text: str, code: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"\x1b[{code}m{text}\x1b[0m"


def build_startup_banner(
    role: str = "backend",
    *,
    name: str = "AUTOXXT",
    subtitle: str = "AI 作业工作台",
    version: str = "",
    port: int = 8000,
    frontend_port: int = 5173,
    color: bool = False,
) -> str:
    """构造启动横幅；color=False 时纯文本（日志抓取/测试可稳定断言）。"""
    lines = [
        _color(logo_art(), "36", color),
        "",
        f"{_color(name, '1;96', color)}  {_color(subtitle, '96', color)}  "
        f"{_color('v' + version, '90', color)}",
    ]
    if role == "frontend":
        lines.extend(
            [
                _color("前端 · Vue3 + Vite", "90", color),
                f"  Web      {_color(f'http://127.0.0.1:{frontend_port}/', '94', color)}",
                f"  API      {_color(f'→ http://127.0.0.1:{port}/api', '90', color)}",
            ]
        )
    else:
        lines.extend(
            [
                _color("后端 · FastAPI", "90", color),
                f"  API      {_color(f'http://127.0.0.1:{port}/', '94', color)}",
                f"  Docs     {_color(f'http://127.0.0.1:{port}/api/docs', '90', color)}",
                f"  ReDoc    {_color(f'http://127.0.0.1:{port}/api/redoc', '90', color)}",
            ]
        )
    lines.extend(["", _color("-" * 66, "90", color)])
    return "\n".join(lines)


def print_startup_logo(
    role: str = "backend",
    *,
    name: str = "AUTOXXT",
    subtitle: str = "AI 作业工作台",
    version: str = "",
    port: int = 8000,
    frontend_port: int = 5173,
) -> None:
    """直接输出到 stdout（flush），保证 uvicorn 终端/PTY 中立即可见。"""
    use_color = (
        sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM") != "dumb"
    )
    print(
        build_startup_banner(
            role,
            name=name,
            subtitle=subtitle,
            version=version,
            port=port,
            frontend_port=frontend_port,
            color=use_color,
        ),
        flush=True,
    )
