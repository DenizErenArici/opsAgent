"""Dışarı giden istek adres kontrolü (SSRF koruması, Aşama 5a; IP sabitleme 5c).

Kiracının verdiği adres (webhook, taranacak yardım merkezi) sunucumuzun iç ağına (127.0.0.1, 10.x, bulut
metadata 169.254.169.254) istek attırmasın: sadece http(s), kullanıcı:şifre yok, adın çözüldüğü HER IP genel olmalı.
`safe_request` adı bir kez çözer ve bağlantıyı kontrol ettiği IP'ye kurar (Host + TLS SNI = asıl ad): kontrol ile
bağlantı arasında DNS'in iç IP'ye dönmesi (rebinding) işe yaramaz. Yönlendirmeler elle izlenir, her adım yeniden kontrol.
"""
import ipaddress
import os
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class UnsafeUrl(ValueError):
    pass


def _local_http_allowed() -> bool:
    return "1" in (os.environ.get("EGRESS_ALLOW_HTTP_LOCAL", "").strip(), os.environ.get("WEBHOOK_ALLOW_HTTP_LOCAL", "").strip())


def check_url(url: str, *, resolve=None) -> str:
    """Adres güvenliyse bağlanılacak IP'yi döner, değilse UnsafeUrl."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:  # bozuk port / köşeli parantez
        raise UnsafeUrl("Adres geçersiz.") from None
    if parts.scheme not in ("https", "http") or not host:
        raise UnsafeUrl("Adres https:// ile başlamalı.")
    if parts.username or parts.password:
        raise UnsafeUrl("Adreste kullanıcı adı/şifre olamaz.")
    if parts.scheme == "http":
        # Sadece geliştirme: örnek kiracı sunucusu (examples/tenant_server) yerelde http ile çalışır.
        if _local_http_allowed() and host in LOCAL_HOSTS:
            return "127.0.0.1"
        raise UnsafeUrl("Adres https:// ile başlamalı.")
    try:  # IP yazılmış adres DNS'e gitmez
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = (resolve or socket.getaddrinfo)(host, port or 443, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            raise UnsafeUrl(f"Adres çözülemedi: {host}") from None
        ips = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    if not ips:
        raise UnsafeUrl(f"Adres çözülemedi: {host}")
    for ip in ips:
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise UnsafeUrl(f"Adres iç ağa çıkıyor ({ip}); sadece genel internet adresleri kabul edilir.")
    return str(ips[0])


REDIRECTS = {301, 302, 303, 307, 308}
_client = httpx.Client(timeout=10, follow_redirects=False)


def safe_request(method: str, url: str, *, resolve=None, client: httpx.Client | None = None,
                 max_redirects: int = 5, headers: dict | None = None, stream: bool = False, **kw) -> httpx.Response:
    """max_redirects=0: yönlendirme yanıtı olduğu gibi döner (webhook). stream=True: çağıran kapatır.
    Yanıtın extensions["final_url"] değeri son adrestir (alan adıyla)."""
    client = client or _client
    for hop in range(max_redirects + 1):
        ip = check_url(url, resolve=resolve)
        parts = urlsplit(url)
        netloc = f"[{ip}]" if ":" in ip else ip
        if parts.port:
            netloc += f":{parts.port}"
        req = client.build_request(method, urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, "")),
                                   # connection: close: havuz anahtarı IP; bağlantı açık kalsa aynı IP'deki başka bir
                                   # alan adı bu TLS bağlantısını (başka SNI, sertifikası kontrol edilmemiş) kullanırdı.
                                   headers={**(headers or {}), "host": parts.netloc, "connection": "close"},
                                   extensions={"sni_hostname": parts.hostname}, **kw)
        r = client.send(req, stream=stream)
        r.extensions["final_url"] = url  # yönlendirme sonrası asıl adres (istek IP'ye gitti)
        if max_redirects == 0 or r.status_code not in REDIRECTS or "location" not in r.headers:
            return r
        r.close()
        if hop == max_redirects:
            break
        url = urljoin(url, r.headers["location"])
        if r.status_code == 303:
            method, kw = "GET", {k: v for k, v in kw.items() if k not in ("content", "data", "json")}
    raise UnsafeUrl("Çok fazla yönlendirme.")
