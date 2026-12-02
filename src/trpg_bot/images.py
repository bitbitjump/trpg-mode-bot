from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx


class UnsafeImage(RuntimeError):
    pass


def ensure_public_https_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UnsafeImage("圖片必須使用含主機名稱的 HTTPS URL")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeImage("圖片主機無法解析") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise UnsafeImage("拒絕連向私人或保留網路位址")


def validate_remote_image(
    url: str, client: httpx.Client, *, max_bytes: int = 8 * 1024 * 1024
) -> None:
    ensure_public_https_url(url)
    with client.stream("GET", url, headers={"Range": "bytes=0-1023"}) as response:
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").split(";", 1)[0]
        if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
            raise UnsafeImage(f"不支援的圖片格式：{content_type or '未知'}")
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > max_bytes:
            raise UnsafeImage("圖片超過大小限制")

