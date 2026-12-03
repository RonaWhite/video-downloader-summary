"""Offline cover regression tests: no paid APIs or live service required."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import httpx
import pytest

from app import thumbnails

URL = "https://i0.hdslb.com/cover.jpg"
JPEG = b"\xff\xd8\xff\xe0" + b"cover"


def install_transport(monkeypatch, handler):
    real_client = httpx.Client
    calls = []

    def client(**kwargs):
        calls.append(kwargs)
        return real_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(thumbnails.httpx, "Client", client)
    return calls


def test_fetch_fallback_cache_and_explicit_network_config(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if "@" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    calls = install_transport(monkeypatch, handler)
    target = tmp_path / "cover.bin"
    assert thumbnails.fetch(URL, target) == (target, "image/jpeg")
    assert thumbnails.fetch(URL, target) == (target, "image/jpeg")
    assert target.read_bytes() == JPEG
    assert len(requests) == 2
    assert requests[0].headers["referer"] == "https://www.bilibili.com/"
    assert calls[0]["trust_env"] is False
    assert calls[0]["follow_redirects"] is False
    assert not list(tmp_path.glob("*.part"))


def test_rejects_redirect_before_contacting_private_host(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    install_transport(monkeypatch, handler)
    with pytest.raises(thumbnails.ThumbnailError, match="允许的来源"):
        thumbnails.fetch(URL, tmp_path / "cover.bin")
    assert len(requests) == 2  # resized and original, neither follows the unsafe destination
    assert all("hdslb.com" in url for url in requests)


def test_allows_validated_relative_redirect(tmp_path, monkeypatch):
    def handler(request):
        if request.url.path != "/final.jpg":
            return httpx.Response(302, headers={"location": "/final.jpg"})
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    install_transport(monkeypatch, handler)
    target = tmp_path / "cover.bin"
    assert thumbnails.fetch(URL, target)[0].read_bytes() == JPEG


@pytest.mark.parametrize("url", ["https://i0.hdslb.com:1234/a", "https://i0.hdslb.com:bad/a"])
def test_rejects_invalid_port(url):
    with pytest.raises(thumbnails.ThumbnailError):
        thumbnails.validate(url)


def test_candidates_preserve_query():
    assert thumbnails._candidates(URL + "?token=abc") == [
        URL + "@480w_270h_1c.webp?token=abc", URL + "?token=abc",
    ]


def test_deadline_expires_before_request(monkeypatch):
    def handler(request):
        pytest.fail("expired budget must not make network requests")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(thumbnails.ThumbnailError, match="超时"):
            thumbnails._download(client, URL, {}, monotonic() - 1)


def test_concurrent_cache_writes_are_atomic(tmp_path, monkeypatch):
    install_transport(monkeypatch, lambda request: httpx.Response(
        200, content=JPEG, headers={"content-type": "image/jpeg"},
    ))
    target = tmp_path / "cover.bin"
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: thumbnails.fetch(URL, target), range(16)))
    assert all(path == target for path, _ in results)
    assert target.read_bytes() == JPEG
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.parametrize("headers,content", [
    ({"content-type": "text/html"}, b"not an image"),
    ({"content-type": "image/jpeg"}, b""),
    ({"content-type": "image/jpeg"}, b"x" * (thumbnails.MAX_BYTES + 1)),
], ids=["wrong-mime", "empty", "oversized"])
def test_invalid_payload_not_cached(tmp_path, monkeypatch, headers, content):
    install_transport(monkeypatch, lambda request: httpx.Response(200, content=content, headers=headers))
    target = tmp_path / "cover.bin"
    with pytest.raises(thumbnails.ThumbnailError):
        thumbnails.fetch(URL, target)
    assert not target.exists()
