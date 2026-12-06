"""Reading credentials without ever putting them in the repo or in chat.

Two sources, in order: the environment, then a key file under the user's
home directory. The key file sits outside the project so it never travels
with the repository, never lands in a sync folder and is never committed.

Nothing in this module prints, logs or returns anything but the credential
itself.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_KEY_DIR = Path.home() / ".catalyst-radar"


def key_file_path(env_var: str = "GEMINI_API_KEY") -> Path:
    """Where the key file lives when the environment variable is not set."""
    return DEFAULT_KEY_DIR / f"{env_var.lower()}.txt"


def read_secret(env_var: str = "GEMINI_API_KEY", path: Path | None = None) -> str | None:
    """The credential, or None when it has not been supplied yet."""
    value = os.environ.get(env_var)
    if value and value.strip():
        return value.strip()

    p = Path(path) if path else key_file_path(env_var)
    if p.exists():
        # utf-8-sig drops a byte-order mark left by some editors.
        text = p.read_text(encoding="utf-8-sig").strip()
        return text or None
    return None
