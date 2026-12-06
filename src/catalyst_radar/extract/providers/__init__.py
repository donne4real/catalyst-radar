"""The extractors being compared, side by side.

* **Extractor A** — `gemini`: a hosted model on the Google AI Studio free tier.
* **Extractor B** — `hf-local` / `hf-zero`: a small open model, run on the
  machine or on a Hugging Face ZeroGPU space.

Both answer the same prompts with the same JSON, which is what makes the
head-to-head comparison meaningful.
"""
from __future__ import annotations

import inspect

from .base import Extractor, ProviderResult
from .gemini import DEFAULT_MODEL, FAST_MODEL, GeminiExtractor
from .hf_zero import HFLocalExtractor, HFZeroGPUExtractor

__all__ = [
    "DEFAULT_MODEL",
    "FAST_MODEL",
    "Extractor",
    "GeminiExtractor",
    "HFLocalExtractor",
    "HFZeroGPUExtractor",
    "ProviderResult",
    "build_extractor",
]

_ALIASES = {
    "gemini": GeminiExtractor,
    "gemini-api": GeminiExtractor,
    "api": GeminiExtractor,
    "hf-local": HFLocalExtractor,
    "local": HFLocalExtractor,
    "hf-zero": HFZeroGPUExtractor,
    "zerogpu": HFZeroGPUExtractor,
    "zero": HFZeroGPUExtractor,
}


def build_extractor(name: str, **kwargs) -> Extractor:
    """Build an extractor by name.

    Unknown keyword arguments are dropped rather than raising, so one call
    site can configure either extractor.
    """
    key = (name or "").strip().lower()
    if key not in _ALIASES:
        raise ValueError(
            f"unknown extractor: {name!r}. Choose one of {sorted(_ALIASES)}."
        )
    cls = _ALIASES[key]
    accepted = inspect.signature(cls.__init__).parameters
    filtered = {k: v for k, v in kwargs.items() if k in accepted}
    return cls(**filtered)
