"""Writing JSON that a browser can read.

`json.dumps` writes `NaN` and `Infinity` for the non-finite floats. Python's
own parser accepts them, so a file like that looks fine from this side of the
screen — but `JSON.parse` in the browser does not, and it rejects the *whole
document*, not just the one field. The dashboard would come up with an empty
measurement section and no error to explain why.

This is not a rare edge case. A channel whose report window holds no picks
produces exactly those values — a hit rate of 0/0, an interval of nothing, a
p-value of nothing — and "nothing" is the honest reading of an empty window.
So the numbers are made safe before they are written: anything that is not
finite becomes `null`, and `null` is what a browser can read back.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def json_safe(value: Any) -> Any:
    """Every non-finite float in the payload replaced by `None`, recursively."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def dump_json(payload: Any, *, indent: int = 2) -> str:
    """A JSON document that any parser — Python's or a browser's — can read."""
    return json.dumps(
        json_safe(payload),
        indent=indent,
        ensure_ascii=False,
        default=str,
        allow_nan=False,
    ) + "\n"


def write_json(path: Path | str, payload: Any, *, indent: int = 2) -> int:
    """Write the payload as JSON and return how many bytes went out.

    The bytes are written as they are, with the newlines they have — Windows
    text mode would otherwise turn every `\n` into `\r\n` and the count would
    not describe the file. Git normalises the line endings on the way into the
    repository either way, so this only keeps the local file honest.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dump_json(payload, indent=indent).encode("utf-8")
    path.write_bytes(data)
    return len(data)
