"""Reading credentials without ever putting them in the repo or in chat.

Three sources, in order: the environment, then a key file under the user's
home directory, then the standard Hugging Face token cache.

The key file sits outside the project so it never travels with the
repository, never lands in a sync folder and is never committed. The Hub
cache is where `hf auth login` puts the token, so a machine that is already
logged in to the Hub needs nothing else.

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
        if text:
            return text

    if env_var.upper() == "HF_TOKEN":
        # `hf auth login` saves the token here. It is the standard place, and
        # a machine that is already logged in to the Hub needs nothing else.
        try:
            from huggingface_hub import get_token
        except ImportError:
            return None
        try:
            cached = get_token()
        except Exception:
            return None
        return cached.strip() if cached and cached.strip() else None
    return None
