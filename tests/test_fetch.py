"""The download of a photo by URL. No test here touches the network."""

import urllib.request
from http.client import HTTPMessage
from io import BytesIO
from types import TracebackType

import pytest

from year_wrap import fetch
from year_wrap.errors import InputError, UsageError

URL = "https://images.example/photo.jpg"


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._stream = BytesIO(data)

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self._stream.read(limit)


class FakeOpener:
    """Stands in for the opener, and records what it was asked for."""

    def __init__(self, data: bytes = b"", error: Exception | None = None) -> None:
        self.data = data
        self.error = error
        self.requests: list[tuple[urllib.request.Request, float]] = []

    def open(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return FakeResponse(self.data)


@pytest.fixture
def opener(monkeypatch: pytest.MonkeyPatch) -> FakeOpener:
    fake = FakeOpener(b"image bytes")
    handlers: list[object] = []

    def build(*given: object) -> FakeOpener:
        handlers.extend(given)
        return fake

    monkeypatch.setattr(urllib.request, "build_opener", build)
    fake.handlers = handlers  # type: ignore[attr-defined]
    return fake


def test_download_returns_the_bytes_and_sends_nothing_personal(opener: FakeOpener) -> None:
    assert fetch.download(URL) == b"image bytes"
    ((request, timeout),) = opener.requests
    assert request.full_url == URL
    assert request.get_method() == "GET"
    assert request.data is None
    assert timeout == fetch.TIMEOUT_SECONDS
    # One header, and it names the tool only.
    assert request.header_items() == [("User-agent", "year-wrap")]
    assert opener.handlers == [fetch._HttpsOnly]  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://images.example/photo.jpg",
        "http://images.example/photo.jpg",
        "https://",
        "https:///photo.jpg",
        "https://[broken/photo.jpg",
    ],
)
def test_only_https_with_a_host(url: str, opener: FakeOpener) -> None:
    with pytest.raises(UsageError, match="https"):
        fetch.download(url)
    assert opener.requests == []


def test_credentials_in_the_url_are_refused(opener: FakeOpener) -> None:
    with pytest.raises(UsageError, match="user name or password"):
        fetch.download("https://user:secret@images.example/photo.jpg")
    assert opener.requests == []


def test_redirect_must_stay_on_https() -> None:
    handler = fetch._HttpsOnly()
    request = urllib.request.Request(URL)
    headers = HTTPMessage()
    with pytest.raises(InputError, match="redirects away from https"):
        handler.redirect_request(
            request, BytesIO(), 302, "Found", headers, "http://images.example/photo.jpg"
        )
    followed = handler.redirect_request(
        request, BytesIO(), 302, "Found", headers, "https://cdn.example/photo.jpg"
    )
    assert followed is not None and followed.full_url == "https://cdn.example/photo.jpg"


def test_failure_does_not_quote_the_url(opener: FakeOpener) -> None:
    opener.error = OSError(f"could not reach {URL}")
    with pytest.raises(InputError) as caught:
        fetch.download(URL)
    assert str(caught.value) == "photo: the URL could not be downloaded"


def test_size_cap(opener: FakeOpener, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_BYTES", 4)
    opener.data = b"12345"
    with pytest.raises(InputError, match="20 MB"):
        fetch.download(URL)
    opener.data = b"1234"
    opener._stream = None  # type: ignore[attr-defined]
    assert fetch.download(URL) == b"1234"


def test_download_itself_is_blocked_once_the_guard_is_on() -> None:
    # The suite runs with the guard on, as a run does after its one download.
    from year_wrap import guard

    with pytest.raises((guard.NetworkBlockedError, InputError)):
        fetch.download("https://localhost:9/photo.jpg")
