"""Runtime guard that aborts on any attempt to use the network."""

import sys

_installed = False


class NetworkBlockedError(BaseException):
    """A socket operation was attempted.

    It derives from BaseException so that a dependency catching Exception
    cannot swallow it.
    """


def _hook(event: str, _args: object) -> None:
    if event.startswith("socket."):
        raise NetworkBlockedError


def install() -> None:
    """Block every ``socket.*`` audit event, name resolution included.

    An audit hook cannot be removed, so the block lasts for the process.
    """
    global _installed
    if not _installed:
        sys.addaudithook(_hook)
        _installed = True
