import http.client
import ipaddress
import socket
import ssl
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    Request,
    build_opener,
)

# Heritage sources are often slow; this limits each socket operation, not the whole download.
REMOTE_IMAGE_TIMEOUT_SECONDS = 120


class RemoteImageError(Exception):
    """The image could not be fetched from the remote source."""


class UnsafeRemoteUrl(RemoteImageError, ValueError):
    """The URL is not http(s) or resolves to a non-public address."""


class RemoteImageUnavailable(RemoteImageError):
    """The remote source failed, timed out or returned no data."""


def _public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global


def assert_public_http_url(url: str) -> None:
    """Reject URLs that would make the server fetch internal or private resources."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeRemoteUrl(url)
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        addresses = socket.getaddrinfo(parts.hostname, port, proto=socket.IPPROTO_TCP)
    except (ValueError, socket.gaierror) as exc:
        raise UnsafeRemoteUrl(url) from exc
    if not addresses or not all(_public_ip(info[4][0]) for info in addresses):
        raise UnsafeRemoteUrl(url)


class _PublicOnlyRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Request | None:
        assert_public_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_opener(headers: list[tuple[str, str]]) -> OpenerDirector:
    # Many archives serve images with broken or self-signed certificates, so
    # verification is skipped for these downloads only, never process-wide.
    opener = build_opener(
        HTTPSHandler(context=ssl._create_unverified_context()),
        _PublicOnlyRedirectHandler(),
    )
    opener.addheaders = headers
    return opener


def fetch_remote_image(url: str, headers: list[tuple[str, str]]) -> bytes:
    """Download an image from a public http(s) URL, following only public redirects."""
    assert_public_http_url(url)
    try:
        with _build_opener(headers).open(url, timeout=REMOTE_IMAGE_TIMEOUT_SECONDS) as response:
            content = response.read()
    except UnsafeRemoteUrl:
        raise
    except (URLError, OSError, http.client.HTTPException) as exc:
        # URLError covers HTTP error statuses; OSError covers timeouts, resets and SSL failures.
        raise RemoteImageUnavailable(url) from exc
    if not content:
        raise RemoteImageUnavailable(url)
    return content
