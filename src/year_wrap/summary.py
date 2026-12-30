"""Encoding of the opt-in JSON summary, whatever the source."""

import json
from collections.abc import Mapping


def encode(summary: Mapping[str, object]) -> bytes:
    """Serialize a summary with sorted keys, so that it is reproducible."""
    return (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
