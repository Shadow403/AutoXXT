"""实验报告 ping 步骤：域名必须解析为真实 IP，不能凭空编造。"""
from __future__ import annotations

from app.services import ai_worker


def test_ping_hosts_parsing() -> None:
    assert ai_worker._ping_hosts("通过ping www.gzgs.edu.cn ，检查网络是否正常，截图。") == ["www.gzgs.edu.cn"]
    assert ai_worker._ping_hosts("ping -c 4 www.gzgs.edu.cn") == ["www.gzgs.edu.cn"]
    assert ai_worker._ping_hosts("PING www.gzgs.edu.cn (202.116.160.10) 56(84) bytes of data.") == ["www.gzgs.edu.cn"]
    assert ai_worker._ping_hosts("ping 202.116.160.10") == []


def test_ping_ip_is_corrected_to_resolved_domain_ip(monkeypatch) -> None:
    monkeypatch.setattr(ai_worker, "_resolve_domain_ipv4", lambda host: "219.136.151.134")
    cmd = "ping -c 4 www.gzgs.edu.cn"
    out = (
        "PING www.gzgs.edu.cn (202.116.160.10) 56(84) bytes of data.\n"
        "64 bytes from 202.116.160.10: icmp_seq=1 ttl=54 time=12.3 ms\n"
        "64 bytes from 202.116.160.10: icmp_seq=2 ttl=54 time=11.8 ms\n"
        "--- www.gzgs.edu.cn ping statistics ---\n"
        "2 packets transmitted, 2 received, 0% packet loss"
    )
    fixed_cmd, fixed_out = ai_worker._fix_ping_domain_ips(cmd, out)
    assert fixed_cmd == cmd
    assert "202.116.160.10" not in fixed_out
    assert fixed_out.count("219.136.151.134") == 3
    assert "PING www.gzgs.edu.cn (219.136.151.134)" in fixed_out
    assert "64 bytes from 219.136.151.134: icmp_seq=1 ttl=54 time=12.3 ms" in fixed_out


def test_ping_dns_notes_contains_real_lookup(monkeypatch) -> None:
    monkeypatch.setattr(ai_worker, "_resolve_domain_ipv4", lambda host: "219.136.151.134")
    notes = ai_worker._ping_dns_notes("任务 3：通过 ping www.gzgs.edu.cn 检查网络，截图。")
    assert "www.gzgs.edu.cn" in notes and "219.136.151.134" in notes
    assert "不得编造" in notes
    assert ai_worker._ping_dns_notes("没有 ping 域名") == ""
