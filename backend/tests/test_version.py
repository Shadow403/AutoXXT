"""版本统一性与核心模块测试。"""
from __future__ import annotations

import sys
from pathlib import Path

from app.core.version import get_version

ROOT = Path(__file__).resolve().parents[2]


def test_version_file_exists() -> None:
    assert (ROOT / "VERSION").exists()


def test_version_matches_vfile() -> None:
    expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert get_version() == expected


def test_new_version_format_and_bump_rules() -> None:
    import re

    expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d{3}\.\d{6}\.\d{3}", expected)
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import bump_version

    # 同一天继续更新：末段累加 1；跨到新日期：末段归 001
    assert bump_version.next_version("001.261216.001", "261216") == "001.261216.002"
    assert bump_version.next_version("001.261216.009", "261216") == "001.261216.010"
    assert bump_version.next_version("001.261216.009", "261217") == "001.261217.001"
    # 旧格式迁移：按新主版本 + 指定日期重新开始当天的第 1 次
    assert bump_version.next_version("20261216.101.001", "261222") == "001.261222.001"


def test_encrypt_password_is_base64() -> None:
    from app.services.chaoxing import encrypt_password

    import base64

    enc = encrypt_password("hello123")
    # 应为可解码的 base64，且长度符合 AES 分块（16 字节的倍数）
    raw = base64.b64decode(enc)
    assert len(raw) % 16 == 0


def test_encrypt_password_matches_known_vector() -> None:
    """与学习通登录页已知明密文对照，确保 AES 算法实现一致。"""
    from app.services.chaoxing import encrypt_password

    assert encrypt_password("helloworld") == "GFL3RJVr+U5oDMFo1uK8rw=="
