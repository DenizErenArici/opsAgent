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


# ---------- IP sabitlemeli istek (Aşama 5c): çözüm bir kez, bağlantı kontrol edilen IP'ye ----------
import httpx  # noqa: E402

from app.core.egress import safe_request  # noqa: E402


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_safe_request_connects_to_checked_ip_once():
    calls, seen = [], {}

    def resolve(host, port, *a, **k):  # ikinci çözüm iç IP döner (rebinding); kullanılmamalı
        calls.append(host)
        ip = "93.184.216.34" if len(calls) == 1 else "10.0.0.5"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    def handler(req):
        seen.update(url=str(req.url), host=req.headers["host"], sni=req.extensions.get("sni_hostname"),
                    conn=req.headers.get("connection"))
        return httpx.Response(200, text="ok")

    r = safe_request("GET", "https://help.example.com/yardim?x=1", resolve=resolve, client=mock_client(handler))
    assert r.status_code == 200 and calls == ["help.example.com"]
    # connection: close → havuzdaki TLS bağlantısı aynı IP'deki başka bir alan adına yeniden kullanılmaz
    assert seen == {"url": "https://93.184.216.34/yardim?x=1", "host": "help.example.com", "sni": "help.example.com",
                    "conn": "close"}
    assert r.extensions["final_url"] == "https://help.example.com/yardim?x=1"


def test_safe_request_ipv6_and_port_in_url():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        return httpx.Response(200)
    safe_request("GET", "https://v6.example.com:8443/a", resolve=fake_resolve("2606:2800:220:1::1"),
                 client=mock_client(handler))
    assert seen["url"] == "https://[2606:2800:220:1::1]:8443/a"


def test_redirect_to_private_rejected():
    def resolve(host, port, *a, **k):
        ip = "93.184.216.34" if host == "help.example.com" else "10.0.0.5"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    def handler(req):
        return httpx.Response(302, headers={"location": "https://intranet.example.com/admin"})
    with pytest.raises(UnsafeUrl, match="iç ağ"):
        safe_request("GET", "https://help.example.com/", resolve=resolve, client=mock_client(handler))


def test_redirect_followed_and_limited():
    hops = []

    def handler(req):
        hops.append(req.url.path)
        n = len(hops)
        return httpx.Response(301, headers={"location": f"/p{n}"}) if n < 3 else httpx.Response(200, text="son")
    r = safe_request("GET", "https://help.example.com/", resolve=fake_resolve("93.184.216.34"), client=mock_client(handler))
    assert r.read() == b"son" and hops == ["/", "/p1", "/p2"] and r.extensions["final_url"] == "https://help.example.com/p2"

    loop = mock_client(lambda req: httpx.Response(302, headers={"location": "/x"}))
    with pytest.raises(UnsafeUrl, match="yönlendirme"):
        safe_request("GET", "https://help.example.com/", resolve=fake_resolve("93.184.216.34"), client=loop)


def test_redirect_returned_when_not_following():
    c = mock_client(lambda req: httpx.Response(302, headers={"location": "https://other.example.com/"}))
    r = safe_request("POST", "https://hooks.example.com/", resolve=fake_resolve("93.184.216.34"), client=c,
                     max_redirects=0, content=b"{}")
    assert r.status_code == 302


def test_egress_local_flag_new_name(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ALLOW_HTTP_LOCAL", "")
    monkeypatch.setenv("EGRESS_ALLOW_HTTP_LOCAL", "1")
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        return httpx.Response(200)
    safe_request("GET", "http://localhost:8040/robots.txt", client=mock_client(handler))
    assert seen["url"] == "http://127.0.0.1:8040/robots.txt"
    monkeypatch.setenv("EGRESS_ALLOW_HTTP_LOCAL", "")
    with pytest.raises(UnsafeUrl):
        check_url("http://127.0.0.1:8040/")
