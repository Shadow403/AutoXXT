"""提交文件名规范化：必须严格满足题目命名规则（如 姓名+学号）。"""
from __future__ import annotations

from pathlib import Path

from app.core.settings import get_settings
from app.core.storage import config_store
from app.services.student_profile import (
    load_student_profile,
    missing_filename_fields,
)
from app.services.submission_agent import apply_required_filename, heuristic_detect_requirement


def test_missing_filename_fields_detects_missing_student_id() -> None:
    assert missing_filename_fields("姓名+学号", {"name": "测试学生", "student_id": ""}) == ["学号"]
    assert missing_filename_fields("姓名+学号", {"name": "", "student_id": "20260001"}) == ["姓名"]
    assert missing_filename_fields("姓名+学号", {"name": "测试学生", "student_id": "20260001"}) == []
    assert missing_filename_fields("个人报告", {"name": "", "student_id": ""}) == []


def test_apply_required_filename_renames_file_on_disk(tmp_path: Path) -> None:
    old = tmp_path / "测试学生.pdf"
    old.write_bytes(b"%PDF-old")
    files = [{"format": "pdf", "filename": "测试学生.pdf", "path": str(old), "size": 8}]
    apply_required_filename(files, "测试学生202600000001")
    expected = tmp_path / "测试学生202600000001.pdf"
    assert files[0]["filename"] == "测试学生202600000001.pdf"
    assert Path(files[0]["path"]) == expected
    assert expected.exists() and not old.exists()
    assert expected.read_bytes() == b"%PDF-old"


def test_heuristic_exposes_explicit_naming_rule() -> None:
    text = (
        "作业标题：期末大报告\n"
        "第 1 题：自我成长报告不少于2500字。电子版命名为“姓名+学号”，注意：以PDF形式提交"
    )
    result = heuristic_detect_requirement(
        text, {"name": "测试学生", "student_id": "202600000001"}, "期末大报告"
    )
    assert result["naming_rule"] == "姓名+学号"
    assert result["filename_stem"] == "测试学生202600000001"
    assert result["formats"] == ["pdf"]


def test_owner_account_without_profile_inherits_default_student_id() -> None:
    settings = get_settings()
    uid = "pytest-owner-default"
    other = "pytest-other-default"
    try:
        owner_profile = load_student_profile(uid, default_name=settings.student_name, default_uid=uid)
        assert owner_profile["student_id"] == settings.student_id
        other_profile = load_student_profile(other, default_name="其他同学", default_uid=other)
        assert other_profile["student_id"] == ""
    finally:
        config_store.for_user(uid).delete("student_profile")
        config_store.for_user(other).delete("student_profile")
