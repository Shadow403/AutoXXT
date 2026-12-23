#!/usr/bin/env python3
"""按规范递增版本号：正式版序号.最后修改日期(YYMMDD).当天修改次数。

- 第一段 001：正式版序号，当前 001 表示第一个正式版；只有发布新的正式版才调整。
- 第二段 261223：最后修改日期（YYMMDD）。
- 第三段 001：当天内修改次数；同一天再次修改末段 +1，跨日归 001。
- 同样兼容旧格式迁移：按指定正式版序号与日期重新开始当天第 1 次修改。

用法：
    python scripts/bump_version.py                 # 按今天日期更新
    python scripts/bump_version.py --date 20261222 # 指定更新日期（YYYY-MM-DD 或 YYMMDD）
    python scripts/bump_version.py --main 002      # 发布下一个正式版时传入
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_version  # noqa: E402

VERSION_RE = re.compile(r"^(\d{3})\.(\d{6})\.(\d{3})$")


def normalize_date(value: str | None) -> str:
    if not value:
        return datetime.now().strftime("%y%m%d")
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 8:
        digits = digits[2:]
    if len(digits) != 6:
        raise ValueError("日期格式应为 YYYY-MM-DD 或 YYMMDD")
    datetime.strptime("20" + digits, "%Y%m%d")
    return digits


def next_version(current: str, date_value: str | None = None, main_version: str | None = None) -> str:
    current = str(current or "").strip()
    match = VERSION_RE.match(current)
    main = main_version or (match.group(1) if match else "001")
    if not re.fullmatch(r"\d{3}", str(main)):
        raise ValueError("正式版序号应为 3 位数字，例如 001")
    date = normalize_date(date_value)
    if match and match.group(2) == date:
        count = int(match.group(3)) + 1
    else:
        count = 1
    if count > 999:
        raise ValueError("当日更新次数已达到上限 999")
    return f"{main}.{date}.{count:03d}"


def main() -> int:
    parser = argparse.ArgumentParser(description="按 正式版序号.最后修改日期.当天修改次数 规则递增版本号")
    parser.add_argument("--date", default="", help="更新日期，YYYY-MM-DD 或 YYMMDD；默认今天")
    parser.add_argument("--main", default="", help="正式版序号（3 位数字）；默认保留 VERSION 中的正式版序号")
    args = parser.parse_args()
    current = sync_version.read_version()
    try:
        version = next_version(current, args.date, args.main or None)
    except ValueError as exc:
        print(f"[error] {exc}")
        return 1
    version_file = ROOT / "VERSION"
    version_file.write_text(version + "\n", encoding="utf-8", newline="\n")
    print(f"版本更新: {current} -> {version}")
    sync_version.sync_pyproject(version)
    sync_version.sync_package_json(version)
    sync_version.sync_package_lock(version)
    print("同步完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
