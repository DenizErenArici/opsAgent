"""Dışarı giden istek adres kontrolü (SSRF koruması, Aşama 5a).

Kiracının verdiği webhook adresi sunucumuzun iç ağına (127.0.0.1, 10.x, bulut metadata 169.254.169.254)
istek attırmasın: sadece https, kullanıcı:şifre yok, adın çözüldüğü HER IP genel olmalı.
Kayıtta ve her gönderimde çağrılır (DNS sonradan iç IP'ye dönebilir).
shortcut: kontrol ile bağlantı arasında DNS yeniden çözülür (rebinding penceresi); kapatmak için httpx'e
çözülmüş IP ile bağlanan özel transport gerekir, canlıya almadan önce.
"""
import ipaddress
import os
import socket
from urllib.parse import urlsplit

LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class UnsafeUrl(ValueError):
    pass


def check_url(url: str, *, resolve=None) -> None:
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
        if os.environ.get("WEBHOOK_ALLOW_HTTP_LOCAL", "").strip() == "1" and host in LOCAL_HOSTS:
            return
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
