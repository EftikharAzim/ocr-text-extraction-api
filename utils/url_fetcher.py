"""
SSRF-guarded download of user-supplied image URLs.

A naive "fetch whatever URL the client sends" lets callers make the server
request internal endpoints (cloud metadata service, localhost admin ports,
private VPC hosts). Every resolved IP is checked against private/reserved
ranges before any connection is made, and redirects are not followed (a
redirect could bounce to a private address after the check).
"""
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from config.settings import settings
from exceptions.custom_exceptions import InvalidURLError
from logger import logger

MAX_DOWNLOAD_BYTES = settings.MAX_FILE_SIZE_MB * 1024 * 1024


def _assert_public_host(hostname: str) -> None:
    """Resolve hostname and reject if ANY resolved address is non-public."""
    try:
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror as e:
        raise InvalidURLError(f"Could not resolve host: {hostname}") from e

    for info in addr_info:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise InvalidURLError(
                f"URL resolves to a non-public address ({ip}); refusing to fetch."
            )


def validate_url(url: str) -> str:
    """Validate scheme and host. Returns the URL if acceptable."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise InvalidURLError(f"Unsupported URL scheme: {parsed.scheme or '(none)'}. Use http or https.")
    if not parsed.hostname:
        raise InvalidURLError("URL has no hostname.")
    _assert_public_host(parsed.hostname)
    return url


async def fetch_image(url: str) -> bytes:
    """
    Download an image from a validated public URL.

    Raises InvalidURLError on any rejection (scheme, private address,
    HTTP error, too large, or non-image content type).
    """
    validate_url(url)

    try:
        async with httpx.AsyncClient(
            timeout=settings.URL_FETCH_TIMEOUT_SECONDS,
            follow_redirects=False,  # a redirect could point back inside the network
        ) as client:
            async with client.stream("GET", url) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    raise InvalidURLError(
                        "URL responded with a redirect; redirects are not followed. "
                        "Provide the final image URL."
                    )
                if response.status_code != 200:
                    raise InvalidURLError(
                        f"URL returned HTTP {response.status_code}."
                    )

                content_type = response.headers.get("content-type", "").split(";")[0].strip()
                if content_type and content_type not in settings.ALLOWED_CONTENT_TYPES:
                    raise InvalidURLError(
                        f"URL content type '{content_type}' is not a supported image type "
                        f"({settings.ALLOWED_CONTENT_TYPES})."
                    )

                chunks = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise InvalidURLError(
                            f"Downloaded content exceeds {settings.MAX_FILE_SIZE_MB}MB limit."
                        )
                    chunks.append(chunk)

                logger.debug(f"Fetched {total} bytes from URL")
                return b"".join(chunks)

    except InvalidURLError:
        raise
    except httpx.HTTPError as e:
        raise InvalidURLError(f"Failed to fetch URL: {e}") from e
