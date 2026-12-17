"""交付的 docx 必须是带截图/排版的完整实验报告，不能被代理重建的空模板覆盖。"""
from __future__ import annotations

from app.services import ai_worker


def test_submission_docx_is_replaced_with_filled_report(tmp_path) -> None:
    report = tmp_path / "202600000001-测试学生-实验九.docx"
    report.write_bytes(b"FULL-REPORT-WITH-37-SCREENSHOTS" * 100)
    out_dir = tmp_path / "submissions" / "task1"
    out_dir.mkdir(parents=True)
    delivered = out_dir / "linux操作系统-实验九-测试学生-202600000001.docx"
    delivered.write_bytes(b"REGENERATED-TEMPLATE-WITHOUT-IMAGES")
    files = [
        {
            "format": "docx",
            "filename": delivered.name,
            "path": str(delivered),
            "size": delivered.stat().st_size,
            "mime": "application/octet-stream",
            "source": "ai_script",
        },
        {"format": "pdf", "filename": "other.pdf", "path": str(out_dir / "other.pdf")},
    ]
    result = ai_worker._ensure_generated_report_in_submission_files(str(report), files)
    assert delivered.read_bytes() == report.read_bytes()
    assert result[0]["format"] == "docx"
    assert result[0]["filename"] == delivered.name
    assert result[0]["size"] == report.stat().st_size
    assert result[0]["source"] == "generated_report"
    assert result[1]["format"] == "pdf"
    assert "size" not in result[1]


def test_submission_docx_helper_ignores_missing_report(tmp_path) -> None:
    delivered = tmp_path / "deliver.docx"
    delivered.write_bytes(b"OLD")
    files = [{"format": "docx", "path": str(delivered)}]
    out = ai_worker._ensure_generated_report_in_submission_files(str(tmp_path / "missing.docx"), files)
    assert out[0]["path"] == str(delivered)
    assert delivered.read_bytes() == b"OLD"
