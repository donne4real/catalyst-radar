"""Extractor B — a small open model, run locally or on a ZeroGPU space.

The point of this extractor is the comparison, not the model. The same
prompts and the same schema are put to a hosted frontier model and to a small
open model, and the two sets of rows are compared event by event in the
backtest.

Two ways to run it:

* `HFLocalExtractor` — a local `transformers` pipeline, for a machine with a
  GPU. No API key, no network.
* `HFZeroGPUExtractor` — a Hugging Face Space running on ZeroGPU, reached
  with `gradio_client`. This is the one that works without a local GPU.

Both are optional: the pipeline runs with whichever extractor is configured,
and the ablation compares whichever two are available. Neither has been
exercised against a live endpoint yet — the model, the Space and the token
are all still to be chosen.
"""
from __future__ import annotations

from .base import ProviderResult

DEFAULT_LOCAL_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


class HFLocalExtractor:
    """Extractor B — a local `transformers` pipeline."""

    def __init__(
        self,
        model_id: str = DEFAULT_LOCAL_MODEL,
        *,
        device: str | None = None,
        max_new_tokens: int = 400,
        temperature: float = 0.0,
    ):
        self.model_id = model_id
        self.name = f"hf-local:{model_id}"
        self.device = device
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self._pipeline = None

    def _load(self):
        if self._pipeline is None:
            try:
                from transformers import pipeline
            except ImportError as exc:  # pragma: no cover - needs the extra
                raise RuntimeError(
                    "transformers is not installed. Install it with "
                    "`pip install catalyst-radar[local]`."
                ) from exc
            self._pipeline = pipeline(
                "text-generation", model=self.model_id, device=self.device
            )
        return self._pipeline

    def extract(self, prompt: str, system: str | None = None) -> ProviderResult:
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            generator = self._load()(
                messages,
                max_new_tokens=self.max_new_tokens,
                temperature=self.temperature,
                do_sample=False,
                return_full_text=False,
            )
        except Exception as exc:
            return ProviderResult(ok=False, error=f"local model failed: {exc}")

        text = self._text_of(generator)
        if not text.strip():
            return ProviderResult(ok=False, error="local model returned nothing")
        return ProviderResult(ok=True, text=text)

    @staticmethod
    def _text_of(generator) -> str:
        if isinstance(generator, list) and generator:
            first = generator[0]
            if isinstance(first, dict):
                generated = first.get("generated_text")
                if isinstance(generated, list):
                    return "".join(
                        part.get("content", "") for part in generated
                        if isinstance(part, dict)
                    )
                return str(generated or "")
            return str(first)
        return str(generator)


class HFZeroGPUExtractor:
    """Extractor B — a Hugging Face Space running on ZeroGPU."""

    def __init__(
        self,
        space_id: str,
        *,
        api_token: str | None = None,
        endpoint: str = "/predict",
    ):
        self.space_id = space_id
        self.name = f"hf-zero:{space_id}"
        self.api_token = api_token
        self.endpoint = endpoint
        self._client = None

    def _load(self):
        if self._client is None:
            try:
                from gradio_client import Client
            except ImportError as exc:  # pragma: no cover - needs the extra
                raise RuntimeError(
                    "gradio_client is not installed. Install it with "
                    "`pip install catalyst-radar[zero]`."
                ) from exc
            self._client = Client(self.space_id, hf_token=self.api_token)
        return self._client

    def extract(self, prompt: str, system: str | None = None) -> ProviderResult:
        full = f"{system}\n\n{prompt}" if system else prompt
        try:
            output = self._load().predict(full, api_name=self.endpoint)
        except Exception as exc:
            return ProviderResult(ok=False, error=f"ZeroGPU space failed: {exc}")

        text = output if isinstance(output, str) else str(output)
        if not text.strip():
            return ProviderResult(ok=False, error="ZeroGPU space returned nothing")
        return ProviderResult(ok=True, text=text)
