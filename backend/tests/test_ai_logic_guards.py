"""AI 实验报告逻辑守护：算术、系统环境版本等确定性校验。"""
from __future__ import annotations

from app.services import ai_worker


def test_bash_arithmetic_is_corrected_to_real_integer_result() -> None:
    cmd = "echo $((202600000001+100-999+202600000001/2026))"
    assert ai_worker._eval_int_expr("202600000001+100-999+202600000001/2026") == 202699999102
    assert ai_worker._arithmetic_expected(cmd) == ["202699999102"]
    fixed_cmd, fixed_out = ai_worker._fix_arithmetic_output(cmd, "202699999101")
    assert fixed_cmd == cmd
    assert fixed_out == "202699999102"


def test_expr_arithmetic_precedence_is_corrected() -> None:
    # expr 3 + 30 / 5 = 3 + 6 = 9（若错误地先算加法会得到 6 或 6.6）
    assert ai_worker._fix_arithmetic_output("expr 3 + 30 / 5", "6")[1] == "9"


def test_arithmetic_notes_and_text_remove_wrong_intermediate() -> None:
    brief = (
        "任务 7：利用$(())算术扩展语法，求以下运行结果   你的学号+100-999+你的学号/2026，用echo显示出来\n"
        "任务 11：9、利用expr,计算3 + 30 / 5，截图。"
    )
    notes = ai_worker._arithmetic_notes(brief, "202600000001")
    assert "202600000001+100-999+202600000001/2026 = 202699999102" in notes
    assert "expr 3 + 30 / 5 = 9" in notes

    cmd = "echo $((202600000001+100-999+202600000001/2026))"
    wrong_text = "我用算术扩展计算，学号/2026 得 100006，最后输出 202699999102。"
    fixed = ai_worker._fix_arithmetic_text(wrong_text, cmd)
    assert "100006" not in fixed
    assert "202699999102" in fixed


def test_el8_environment_is_enforced_not_centosk10_or_el9() -> None:
    notes = ai_worker._environment_notes("wget mysql84-community-release-el8-3.noarch.rpm")
    assert notes and "el8" in notes and "CentOS" in notes
    assert ai_worker._normalize_el8_text("CentOS Stream 10 (Tencent OS)") == "CentOS Linux 8 (Core)"
    assert "4.18.0" in ai_worker._normalize_el8_text("Kernel 6.6.0 on an x86_64")
    assert ai_worker._normalize_el8_text("mariadb-10.5.22-1.el9.x86_64") == "mariadb-10.5.22-1.el8.x86_64"
    assert ai_worker._normalize_el8_text("mysql-community-server 8.4.3-1.el9") == "mysql-community-server 8.4.3-1.el8"
    assert ai_worker._environment_notes("普通 CentOS 7 命令，没有版本标记") == ""
