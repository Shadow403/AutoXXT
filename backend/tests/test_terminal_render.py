"""终端截图渲染：单行与多行命令（模型返回脚本/多条命令）都能正常生成 PNG。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.services.terminal_render import (
    render_gui_panel,
    render_terminal,
    render_transcript,
    render_vim_session,
)


def test_render_terminal_supports_multiline_commands(tmp_path: Path) -> None:
    out = tmp_path / "multi.png"
    render_terminal(
        "root@202600000001:~# ",
        "vim example.sh\ncat example.sh\nbash example.sh",
        "/root\n总用量 24\ndrwx------. 5 root root 4096 12月 7 10:12 .",
        out,
    )
    assert out.exists() and out.stat().st_size > 0
    with Image.open(out) as img:
        assert img.width >= 320
        # 3 行命令 + 3 行输出（每行 22px）+ 上下内边距 14px*2
        assert img.height == 6 * 22 + 28


def test_render_terminal_single_line_unchanged(tmp_path: Path) -> None:
    out = tmp_path / "single.png"
    render_terminal("root@host:~# ", "whoami", "root", out)
    assert out.exists() and out.stat().st_size > 0
    with Image.open(out) as img:
        assert img.width >= 320


def test_render_gui_panel_for_vmware_network_settings(tmp_path: Path) -> None:
    """实验九第1步是 Windows/VMware 图形界面，应渲染浅色设置窗口而非伪造终端。"""
    out = tmp_path / "gui.png"
    render_gui_panel(
        "网络连接",
        ["VMnet1  仅主机模式  已启用", "VMnet8  NAT 模式  已启用"],
        out,
    )
    assert out.exists() and out.stat().st_size > 0
    with Image.open(out) as img:
        assert img.width == 880
        assert img.height >= 140
        # 浅色面板背景（而不是终端深色）
        assert img.convert("RGB").getpixel((5, img.height - 5))[0] > 200


def test_render_terminal_empty_cmd_omits_prompt_for_login_screen(tmp_path: Path) -> None:
    """VMware 登录界面这类 cmd 为空的任务：只渲染登录画面，不在最上方伪造 root 命令提示符。"""
    out = tmp_path / "login.png"
    render_terminal(
        "root@202600000001:~# ",
        "",
        "CentOS Linux 7 (Core)\nlocalhost login: root\nPassword: ",
        out,
    )
    with Image.open(out) as img:
        # 仅 3 行登录画面 + 上下内边距；若多出绿色提示符会变成 4 行
        assert img.height == 3 * 22 + 28


def test_render_transcript_interleaves_outputs_and_mysql_continuation(tmp_path: Path) -> None:
    """exchange 按顺序交错输出；bc 输入无提示符；MySQL 未结束的多行 SQL 用 -> 续行。"""
    out = tmp_path / "transcript.png"
    render_transcript(
        [
            {"prompt": "root@host:~# ", "cmd": "bc -q", "output": ""},
            {"prompt": "", "cmd": "255*366", "output": "93330"},
            {"prompt": "mysql> ", "cmd": "CREATE TABLE t (\n id INT\n);", "output": "Query OK"},
        ],
        out,
    )
    with Image.open(out) as img:
        assert img.width >= 320
        # 1 cmd + (1 plain + 1 output) + (3 SQL prompt/continuation + 1 output) = 7 行
        assert img.height == 7 * 22 + 28


def test_render_vim_session_combines_editor_and_shell_output(tmp_path: Path) -> None:
    out = tmp_path / "vim_session.png"
    render_vim_session(
        "var.sh",
        ["#!/bin/bash", "var=dteails", 'echo "$var OK1"'],
        [{"prompt": "root@host:~# ", "cmd": "bash var.sh", "output": "dteails OK1"}],
        out,
    )
    with Image.open(out) as img:
        assert img.width >= 560
        # 编辑器画面 + 间隔 + shell 两行
        assert img.height > 3 * 22 + 28
