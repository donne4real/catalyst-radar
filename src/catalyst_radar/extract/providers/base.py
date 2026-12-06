"""The extractor interface.

Two implementations — a hosted API model and a small open model — answer the
same prompt with the same JSON, so their rows can be compared directly in the
ablation. Neither is trusted: what comes back is a proposal that still has to
pass the guards.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class ProviderResult:
    """One reply from one extractor."""

    ok: bool
    text: str = ""
    error: str = ""
    prompt_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0
    raw: dict = field(default_factory=dict)


@runtime_checkable
class Extractor(Protocol):
    """What the runner needs from a model."""

    name: str

    def extract(self, prompt: str, system: str | None = None) -> ProviderResult: ...
