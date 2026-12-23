"""外部链接导入：地址校验、固定连接已校验的 IP、大小与重定向限制。"""

import asyncio
import socket

import httpx
import pytest

from app.core.exceptions import ValidationError
from app.services import url_import
from app.services.url_import import fetch_public_file, is_public_ip


@pytest.mark.parametrize(
    "ip,public",
    [
        ("8.8.8.8", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1%en0", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:169.254.169.254", False),
        ("2002:7f00:1::", False),
        ("64:ff9b::a00:5", False),
        ("64:ff9b::808:808", True),
    ],
)
def test_public_ip(ip, public):
    assert is_public_ip(ip) is public


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8100/api/health",
        "http://localhost:5173/",
        "http://192.168.1.1/secret.md",
        "http://2130706433/",
        "http://[::1]/",
        "file:///etc/passwd",
        "http://user:pass@example.com/a.md",
        "http://",
        "不是链接",
    ],
)
async def test_rejects_unsafe_urls(url):
    with pytest.raises(ValidationError):
        await fetch_public_file(url)


def resolver(monkeypatch, *answers):
    """依次返回各次解析结果，最后一个重复使用。返回被解析的域名列表。"""
    asked, queue = [], list(answers)

    async def getaddrinfo(self, host, port, **_):
        asked.append(host)
        ips = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)
    return asked


@pytest.mark.asyncio
async def test_connects_to_checked_ip_with_original_name(monkeypatch):
    # 第二次解析会返回内网地址：若连接时重新解析，就会打到内网
    asked = resolver(monkeypatch, ["93.184.216.34"], ["127.0.0.1"])
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(
            200,
            stream=httpx.ByteStream(b"# ok"),
            headers={"content-type": "text/markdown; charset=utf-8"},
        )

    file = await fetch_public_file(
        "https://docs.example.com:8443/a.md?x=1", transport=httpx.MockTransport(respond)
    )
    [request] = seen
    assert request.url.host == "93.184.216.34" and request.url.port == 8443
    assert request.headers["host"] == "docs.example.com:8443"
    assert request.extensions["sni_hostname"] == "docs.example.com"
    assert (file.data, file.content_type) == (b"# ok", "text/markdown")
    assert file.url == "https://docs.example.com:8443/a.md?x=1"
    assert asked == ["docs.example.com"]


@pytest.mark.asyncio
async def test_any_private_answer_is_rejected(monkeypatch):
    resolver(monkeypatch, ["93.184.216.34", "10.0.0.1"])
    with pytest.raises(ValidationError, match="内网"):
        await fetch_public_file("http://mixed.example.com/a.md")


@pytest.mark.asyncio
async def test_redirects_are_rechecked_and_limited(monkeypatch):
    resolver(monkeypatch, ["93.184.216.34"], ["127.0.0.1"])

    def redirect(request):
        return httpx.Response(
            302, headers={"location": "http://internal.example.com/x"}
        )

    with pytest.raises(ValidationError, match="内网"):
        await fetch_public_file(
            "http://a.example.com/", transport=httpx.MockTransport(redirect)
        )

    resolver(monkeypatch, ["93.184.216.34"])
    paths = []

    def loop(request):
        paths.append(request.url.path)
        return httpx.Response(302, headers={"location": f"next{len(paths)}"})

    with pytest.raises(ValidationError, match="重定向"):
        await fetch_public_file(
            "http://a.example.com/d/", transport=httpx.MockTransport(loop)
        )
    assert paths == ["/d/", "/d/next1", "/d/next2", "/d/next3"]


@pytest.mark.asyncio
async def test_oversized_download_is_stopped_early(monkeypatch):
    """真实 TCP 服务器持续发送且不声明长度，必须在到达上限时断开。"""
    sent = 0
    closed = asyncio.Event()

    async def handle(reader, writer):
        nonlocal sent
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
        try:
            for _ in range(2000):
                writer.write(b"x" * 65536)
                await writer.drain()
                sent += 65536
        except ConnectionError:
            pass
        finally:
            closed.set()

    monkeypatch.setattr(url_import, "is_public_ip", lambda ip: True)
    monkeypatch.setattr(url_import, "MAX_BYTES", 1024 * 1024)
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(ValidationError, match="15MB"):
            await fetch_public_file(f"http://127.0.0.1:{port}/big")
        await asyncio.wait_for(closed.wait(), 5)
        assert sent < 20 * 1024 * 1024
    finally:
        server.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response,message",
    [
        (httpx.Response(404), "404"),
        (httpx.Response(200, stream=httpx.ByteStream(b"")), "为空"),
        (
            httpx.Response(200, headers={"content-length": str(99 * 1024 * 1024)}),
            "15MB",
        ),
        (
            httpx.Response(
                200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"x")
            ),
            "压缩",
        ),
        (httpx.ConnectError("connect to 10.1.2.3 failed"), "连接外部服务器失败"),
    ],
)
async def test_failures_have_safe_messages(monkeypatch, response, message):
    resolver(monkeypatch, ["93.184.216.34"])

    def respond(_):
        if isinstance(response, Exception):
            raise response
        return response

    with pytest.raises(ValidationError, match=message) as error:
        await fetch_public_file(
            "http://a.example.com/", transport=httpx.MockTransport(respond)
        )
    assert "10.1.2.3" not in str(error.value)
