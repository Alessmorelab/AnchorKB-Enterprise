"""抓取公网文档。先解析并校验地址，再连接已校验的 IP，防止 DNS 在两步之间被改写。"""

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.core.exceptions import ValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)

MAX_BYTES = 15 * 1024 * 1024
MAX_REDIRECTS = 3
TOTAL_TIMEOUT_SECONDS = 40
_USER_AGENT = "AnchorKB-Enterprise-Connector/1.0"
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


@dataclass(frozen=True)
class FetchedFile:
    data: bytes
    content_type: str
    url: str


def is_public_ip(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        # IPv6 可以包装 IPv4 地址，按实际到达的地址判断
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            ip = inner
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


async def resolve_public(raw_url: str) -> tuple[httpx.URL, str]:
    """返回规范化的 URL 和已校验的 IP。域名的任一解析结果不是公网地址即拒绝。"""
    try:
        url = httpx.URL(raw_url.strip())
    except httpx.InvalidURL as exc:
        raise ValidationError("链接格式不正确") from exc
    if url.scheme not in ("http", "https") or not url.host:
        raise ValidationError("仅支持有效的 http/https 外部文档链接")
    if url.userinfo:
        raise ValidationError("链接中不能包含用户名或密码")
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            url.host, port, type=socket.SOCK_STREAM
        )
    except (socket.gaierror, UnicodeError) as exc:
        raise ValidationError(f"无法解析域名：{url.host}") from exc
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(is_public_ip(a) for a in addresses):
        raise ValidationError("禁止抓取本机、内网或保留网段地址")
    return url, addresses[0]


async def _get(client: httpx.AsyncClient, raw_url: str) -> FetchedFile | str:
    """返回文件，或需要继续访问的重定向地址。"""
    url, ip = await resolve_public(raw_url)
    request = client.build_request(
        "GET",
        url.copy_with(host=ip),
        headers={
            "Host": url.netloc.decode("ascii"),
            "User-Agent": _USER_AGENT,
            # 不接受压缩，避免小响应解压成超大内容
            "Accept-Encoding": "identity",
        },
        # TLS 握手与证书校验仍使用原域名
        extensions={"sni_hostname": url.raw_host.decode("ascii")},
    )
    response = await client.send(request, stream=True)
    try:
        if response.is_redirect and response.headers.get("location"):
            return urljoin(str(url), response.headers["location"])
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValidationError("外部服务器返回了压缩内容，无法导入")
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BYTES:
            raise ValidationError("外部文档超过 15MB 限制")
        data = bytearray()
        async for block in response.aiter_raw():
            data += block
            if len(data) > MAX_BYTES:
                raise ValidationError("外部文档超过 15MB 限制")
        if not data:
            raise ValidationError("外部文档为空")
        return FetchedFile(
            data=bytes(data),
            content_type=response.headers.get("content-type", "")
            .split(";", 1)[0]
            .strip()
            .lower(),
            url=str(url),
        )
    finally:
        await response.aclose()


async def fetch_public_file(
    raw_url: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> FetchedFile:
    """每次重定向都重新校验地址。不使用环境变量中的代理，否则实际连接不受校验约束。"""
    try:
        async with (
            asyncio.timeout(TOTAL_TIMEOUT_SECONDS),
            httpx.AsyncClient(
                timeout=15.0, trust_env=False, transport=transport
            ) as client,
        ):
            target = raw_url
            for _ in range(MAX_REDIRECTS + 1):
                result = await _get(client, target)
                if isinstance(result, FetchedFile):
                    return result
                target = result
        raise ValidationError("外部链接重定向次数过多")
    except httpx.HTTPStatusError as exc:
        raise ValidationError(
            f"外部服务器返回 {exc.response.status_code}，无法导入"
        ) from exc
    except (httpx.HTTPError, TimeoutError) as exc:
        logger.warning("import url failed: %s", type(exc).__name__)
        raise ValidationError("连接外部服务器失败或超时") from exc
