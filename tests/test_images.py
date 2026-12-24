import pytest

from trpg_bot.images import UnsafeImage, ensure_public_https_url
from trpg_bot.images import validate_remote_image
import httpx


def test_image_must_use_https_before_dns_lookup():
    with pytest.raises(UnsafeImage, match="HTTPS"):
        ensure_public_https_url("http://example.com/image.png")


def test_image_must_have_hostname():
    with pytest.raises(UnsafeImage, match="HTTPS"):
        ensure_public_https_url("https:///image.png")


@pytest.fixture
def public_dns(monkeypatch):
    def resolve(hostname, *args, **kwargs):
        address = "127.0.0.1" if hostname == "127.0.0.1" else "8.8.8.8"
        return [(2, 1, 6, "", (address, 443))]
    monkeypatch.setattr("trpg_bot.images.socket.getaddrinfo", resolve)


@pytest.mark.parametrize("destination", ["http://example.com/image.png", "https://127.0.0.1/private"])
def test_image_redirect_is_checked_before_following(public_dns, destination):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(302, headers={"location": destination})
        return httpx.Response(200, headers={"content-type": "image/png"})

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    with pytest.raises(UnsafeImage):
        validate_remote_image("https://example.com/image.png", client)
    assert len(calls) == 1


def test_public_relative_image_redirect_still_works(public_dns):
    calls = []
    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(302, headers={"location": "/real.png"})
        return httpx.Response(200, headers={"content-type": "image/png", "content-length": "100"})
    validate_remote_image("https://example.com/image.png", httpx.Client(transport=httpx.MockTransport(handler)))
    assert calls == ["https://example.com/image.png", "https://example.com/real.png"]


def test_partial_image_response_checks_total_size(public_dns):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        206, headers={"content-type": "image/png", "content-length": "5", "content-range": "bytes 0-4/9000000"})))
    with pytest.raises(UnsafeImage, match="大小"):
        validate_remote_image("https://example.com/image.png", client)


def test_image_redirect_loop_is_bounded(public_dns):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "/loop.png"})
    with pytest.raises(UnsafeImage, match="次數"):
        validate_remote_image("https://example.com/loop.png", httpx.Client(transport=httpx.MockTransport(handler)))
    assert len(calls) == 6

