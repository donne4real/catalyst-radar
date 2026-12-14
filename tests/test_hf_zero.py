"""Extractor B — the Space provider.

The provider is the one part of extractor B that talks to something outside
this repository, so these tests check the two things that break silently: the
token argument, whose name changed between gradio_client versions, and the
argument order the Space is called with.
"""
from __future__ import annotations

import inspect

import pytest

from catalyst_radar.extract.providers import build_extractor
from catalyst_radar.extract.providers.base import ProviderResult
from catalyst_radar.extract.providers.hf_zero import HFZeroGPUExtractor

# Captured before any test patches it: the real client's signature is what
# decides which name the token goes under.
pytest.importorskip('gradio_client')
from gradio_client import Client as RealClient

REAL_SIGNATURE = inspect.signature(RealClient.__init__).parameters


class FakeClient:
    """Stands in for gradio_client.Client.

    The constructor takes the same arguments as the real one in the version
    installed here, because the provider reads that signature to decide how
    to pass the token.
    """

    def __init__(self, src, token=None, **kwargs):
        self.src = src
        self.token = token
        self.kwargs = kwargs
        self.calls: list[tuple] = []

    def predict(self, *args, api_name=None, **kwargs):
        self.calls.append((args, api_name))
        return '{"relevant": false, "ticker": null}'


@pytest.fixture
def fake_client(monkeypatch):
    """Replace the client class so nothing touches the network."""
    created: dict = {}

    def factory(src, token=None, **kwargs):
        client = FakeClient(src, token=token, **kwargs)
        created["client"] = client
        return client

    import gradio_client

    monkeypatch.setattr(gradio_client, "Client", factory)
    return created


def test_the_token_is_passed_under_the_name_this_version_wants(fake_client):
    """gradio_client renamed `hf_token` to `token`; the provider must follow.

    A call written for one version raises `TypeError` on the other, and the
    error would only surface on the first live call — after the Space was
    built and the run was half done.
    """
    expected = "token" if "token" in REAL_SIGNATURE else "hf_token"

    extractor = HFZeroGPUExtractor("owner/space", api_token="hf_secret")
    extractor._client = None
    extractor._load()

    client = fake_client["client"]
    assert expected in REAL_SIGNATURE
    if expected == "token":
        assert client.token == "hf_secret"
    else:
        assert client.kwargs["hf_token"] == "hf_secret"


def test_the_system_prompt_is_its_own_argument(fake_client):
    """The Space gives the model a real system role, as extractor A gets."""
    extractor = HFZeroGPUExtractor("owner/space", api_token="hf_secret")
    extractor._client = None

    result = extractor.extract("HEADLINE: x", system="You are an extractor.")

    client = fake_client["client"]
    assert result.ok
    assert client.calls == [(("HEADLINE: x", "You are an extractor."), "/predict")]


def test_a_missing_system_prompt_is_sent_as_an_empty_string(fake_client):
    extractor = HFZeroGPUExtractor("owner/space", api_token="hf_secret")
    extractor._client = None

    extractor.extract("HEADLINE: x")

    args, _ = fake_client["client"].calls[0]
    assert args == ("HEADLINE: x", "")


def test_a_failed_call_is_an_error_not_a_crash(monkeypatch):
    class Broken:
        def __init__(self, src, **kwargs):
            pass

        def predict(self, *args, api_name=None, **kwargs):
            raise RuntimeError("the space is asleep")

    import gradio_client

    monkeypatch.setattr(gradio_client, "Client", Broken)

    extractor = HFZeroGPUExtractor("owner/space", api_token="hf_secret")
    extractor._client = None

    result = extractor.extract("HEADLINE: x")

    assert not result.ok
    assert "the space is asleep" in result.error


def test_an_empty_reply_is_not_an_answer(monkeypatch):
    class Empty:
        def __init__(self, src, **kwargs):
            pass

        def predict(self, *args, api_name=None, **kwargs):
            return "   "

    import gradio_client

    monkeypatch.setattr(gradio_client, "Client", Empty)

    extractor = HFZeroGPUExtractor("owner/space", api_token="hf_secret")
    extractor._client = None

    result = extractor.extract("HEADLINE: x")

    assert not result.ok
    assert "nothing" in result.error


def test_the_extractor_is_named_after_the_space():
    extractor = HFZeroGPUExtractor("owner/catalyst-extractor", api_token="x")
    assert extractor.name == "hf-zero:owner/catalyst-extractor"


def test_the_cli_can_build_the_space_extractor():
    extractor = build_extractor("hf-zero", space_id="owner/space")

    assert isinstance(extractor, HFZeroGPUExtractor)
    assert extractor.space_id == "owner/space"


def test_the_token_is_read_from_the_key_file(monkeypatch, tmp_path):
    """The credential comes from a file outside the project, never from argv."""
    from catalyst_radar import secrets

    key_dir = tmp_path / ".catalyst-radar"
    key_dir.mkdir()
    (key_dir / "hf_token.txt").write_text("hf_secret_from_file\n", encoding="utf-8")

    monkeypatch.setattr(secrets, "DEFAULT_KEY_DIR", key_dir)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    extractor = HFZeroGPUExtractor("owner/space")

    assert extractor.api_token == "hf_secret_from_file"


def test_the_environment_wins_over_the_key_file(monkeypatch, tmp_path):
    from catalyst_radar import secrets

    key_dir = tmp_path / ".catalyst-radar"
    key_dir.mkdir()
    (key_dir / "hf_token.txt").write_text("from_file", encoding="utf-8")

    monkeypatch.setattr(secrets, "DEFAULT_KEY_DIR", key_dir)
    monkeypatch.setenv("HF_TOKEN", "from_environment")

    extractor = HFZeroGPUExtractor("owner/space")

    assert extractor.api_token == "from_environment"


def test_a_token_logged_in_to_the_hub_is_found(monkeypatch, tmp_path):
    """`hf auth login` saves the token in the standard Hub cache.

    A machine that is already logged in to the Hub should not need a second
    copy of the credential.
    """
    from catalyst_radar import secrets

    key_dir = tmp_path / ".catalyst-radar"
    key_dir.mkdir()
    monkeypatch.setattr(secrets, "DEFAULT_KEY_DIR", key_dir)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    import huggingface_hub

    monkeypatch.setattr(huggingface_hub, "get_token", lambda: "from_the_hub_cache")

    extractor = HFZeroGPUExtractor("owner/space")

    assert extractor.api_token == "from_the_hub_cache"


def test_no_token_anywhere_is_not_an_error(monkeypatch, tmp_path):
    """A missing token is None, not a crash — the caller decides what to do."""
    from catalyst_radar import secrets

    key_dir = tmp_path / ".catalyst-radar"
    key_dir.mkdir()
    monkeypatch.setattr(secrets, "DEFAULT_KEY_DIR", key_dir)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    import huggingface_hub

    monkeypatch.setattr(huggingface_hub, "get_token", lambda: None)

    extractor = HFZeroGPUExtractor("owner/space")

    assert extractor.api_token is None
