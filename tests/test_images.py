import pytest

from trpg_bot.images import UnsafeImage, ensure_public_https_url


def test_image_must_use_https_before_dns_lookup():
    with pytest.raises(UnsafeImage, match="HTTPS"):
        ensure_public_https_url("http://example.com/image.png")


def test_image_must_have_hostname():
    with pytest.raises(UnsafeImage, match="HTTPS"):
        ensure_public_https_url("https:///image.png")

