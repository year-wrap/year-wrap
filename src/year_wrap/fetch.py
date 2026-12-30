"""Download of a photo by URL: the one place the tool uses the network.

The CLI calls this before it opens the export, and blocks every socket
straight after. The request therefore cannot carry anything from the export.
It carries the URL the user typed, and reaches the host named in it.
"""

import urllib.parse
import urllib.request
from http.client import HTTPMessage
from typing import IO

from year_wrap.errors import InputError, UsageError

MAX_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 20
USER_AGENT = "year-wrap"


def check(url: str) -> None:
    """Refuse anything but a plain HTTPS address."""
    try:
        parts = urllib.parse.urlsplit(url)
        usable = parts.scheme.lower() == "https" and bool(parts.hostname)
        plain = parts.username is None and parts.password is None
    except ValueError:
        usable = plain = False
    if not usable:
        raise UsageError("--photo: a URL must start with the https scheme and name a host")
    if not plain:
        raise UsageError("--photo: a URL must not carry a user name or password")


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to another HTTPS address."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise InputError("photo: the URL redirects away from https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str) -> bytes:
    """Return the bytes at ``url``. Nothing is written to disk.

    The request has no cookie and no identifying header.
    """
    check(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.build_opener(_HttpsOnly).open(
            request, timeout=TIMEOUT_SECONDS
        ) as response:
            data: bytes = response.read(MAX_BYTES + 1)
    except InputError:
        raise
    except Exception:
        # The error of the network library may quote the URL, so it is dropped.
        raise InputError("photo: the URL could not be downloaded") from None
    if len(data) > MAX_BYTES:
        raise InputError("photo: the download is larger than the 20 MB limit")
    return data
