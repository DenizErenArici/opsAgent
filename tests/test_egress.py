"""Webhook adres kontrolü (SSRF): sadece https ve genel IP'ler."""
import socket

import pytest

from app.core.egress import UnsafeUrl, check_url


def fake_resolve(*ips):
    def resolve(host, port, *a, **k):
        fam = lambda ip: socket.AF_INET6 if ":" in ip else socket.AF_INET  # noqa: E731
        return [(fam(ip), socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]
    return resolve


def test_https_public_ok():
    check_url("https://hooks.example.com/opsagent", resolve=fake_resolve("93.184.216.34"))


def test_http_rejected():
    with pytest.raises(UnsafeUrl):
        check_url("http://hooks.example.com/x", resolve=fake_resolve("93.184.216.34"))


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.169.254",
                                "0.0.0.0", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1"])
def test_private_ips_rejected(ip):
    with pytest.raises(UnsafeUrl, match="iç ağ"):
        check_url("https://evil.example.com/", resolve=fake_resolve(ip))


def test_any_private_answer_rejects():
    with pytest.raises(UnsafeUrl):
        check_url("https://mixed.example.com/", resolve=fake_resolve("93.184.216.34", "10.0.0.1"))


@pytest.mark.parametrize("url", ["https://u:p@x.com/", "ftp://x.com/", "https://", "x.com/hook", "https://x.com:99999/"])
def test_userinfo_and_bad_scheme_rejected(url):
    with pytest.raises(UnsafeUrl):
        check_url(url, resolve=fake_resolve("93.184.216.34"))


def test_unresolvable_rejected():
    def boom(*a, **k):
        raise socket.gaierror("no")
    with pytest.raises(UnsafeUrl, match="çözülemedi"):
        check_url("https://nope.invalid/", resolve=boom)


def test_local_http_allowed_with_flag(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ALLOW_HTTP_LOCAL", "1")
    check_url("http://127.0.0.1:8020/hook", resolve=fake_resolve("127.0.0.1"))
    check_url("http://localhost:8020/hook", resolve=fake_resolve("127.0.0.1"))
    with pytest.raises(UnsafeUrl):
        check_url("http://10.0.0.1/hook", resolve=fake_resolve("10.0.0.1"))
    with pytest.raises(UnsafeUrl):  # bayrak https ile iç adrese izin vermez
        check_url("https://internal.example.com/", resolve=fake_resolve("10.0.0.1"))
