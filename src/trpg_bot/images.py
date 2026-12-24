from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse

import httpx


class UnsafeImage(RuntimeError):
    pass


def ensure_public_https_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UnsafeImage("圖片必須使用含主機名稱的 HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeImage("圖片 URL 不可包含登入憑證")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeImage("圖片主機無法解析") from exc
    if not addresses:
        raise UnsafeImage("圖片主機無法解析")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise UnsafeImage("拒絕連向私人或保留網路位址")


def validate_remote_image(
    url: str, client: httpx.Client, *, max_bytes: int = 8 * 1024 * 1024
) -> None:
    for _ in range(6):
        ensure_public_https_url(url)
        # Validate each Location before contacting it, regardless of client defaults.
        with client.stream("GET", url, headers={"Range": "bytes=0-1023"}, follow_redirects=False) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise UnsafeImage("圖片轉址缺少目的地")
                url = str(response.url.join(location))
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
                raise UnsafeImage(f"不支援的圖片格式：{content_type or '未知'}")
            try:
                lengths = []
                if content_length := response.headers.get("content-length"):
                    lengths.append(int(content_length))
                if content_range := response.headers.get("content-range"):
                    match = re.fullmatch(r"bytes \d+-\d+/(\d+|\*)", content_range)
                    if not match:
                        raise ValueError("invalid Content-Range")
                    if match[1] != "*":
                        lengths.append(int(match[1]))
                if any(length < 0 for length in lengths):
                    raise ValueError("negative size")
            except ValueError as exc:
                raise UnsafeImage("圖片大小回應格式無效") from exc
            if any(length > max_bytes for length in lengths):
                raise UnsafeImage("圖片超過大小限制")
            return
    raise UnsafeImage("圖片轉址次數過多")

