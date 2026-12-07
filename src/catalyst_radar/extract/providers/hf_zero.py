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
and the ablation compares whichever two are available.

**The Space contract.** The Space exposes one endpoint, `/predict`, taking
`(prompt, system)` and returning the model's reply as text. The system prompt
is passed separately so the small model gets a real system role, exactly as
extractor A does — the comparison is between models, not between two ways of
delivering a prompt.

**The token.** The Space is reached with the caller's own Hugging Face token,
so the GPU time is drawn from that account's ZeroGPU quota. The token is read
from the environment or from a key file outside the project, never from a
command line and never from a log.
"""
from __future__ import annotations

import inspect

from ...secrets import read_secret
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
        self.api_token = api_token or read_secret("HF_TOKEN")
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
            self._client = Client(self.space_id, **self._token_kwargs(Client))
        return self._client

    def _token_kwargs(self, Client) -> dict:
        """The token argument, under whichever name this version wants.

        gradio_client renamed `hf_token` to `token` in 2.x and dropped the old
        name, so a call written for one version raises `TypeError` on the
        other — and that error would only surface on the first live call,
        after the Space was built and the run was half done. The signature is
        read rather than the version number, because the signature is the
        thing that actually decides.
        """
        accepted = inspect.signature(Client).parameters
        for name in ("token", "hf_token"):
            if name in accepted:
                return {name: self.api_token}
        return {}

    def extract(self, prompt: str, system: str | None = None) -> ProviderResult:
        # The system prompt goes in as its own argument so the Space can give
        # the model a real system role, the same one extractor A gets.
        try:
            output = self._load().predict(
                prompt, system or "", api_name=self.endpoint
            )
        except Exception as exc:
            return ProviderResult(ok=False, error=f"ZeroGPU space failed: {exc}")

        text = output if isinstance(output, str) else str(output)
        if not text.strip():
            return ProviderResult(ok=False, error="ZeroGPU space returned nothing")
        return ProviderResult(ok=True, text=text)
