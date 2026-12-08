"""The command line writes what it was asked to write.

`results.md` is the document a person reads. The weekly job asks for that
document **and** the JSON the dashboard reads, and the document used to be
skipped whenever the JSON was asked for — so the numbers in the repository
drifted away from the numbers on the page, with nothing to notice it.

The test here is deliberately about the command line rather than about the
harness: the harness is tested elsewhere, and what broke here was a flag
combination, not a measurement.
"""
from __future__ import annotations

from pathlib import Path

from catalyst_radar import cli
from catalyst_radar.eval import report as eval_report
from catalyst_radar.eval import runner as eval_runner


class FakeStore:
    """Stands in for the store: the eval branch only needs a context manager."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSettings:
    def __init__(self, db_path: Path):
        self._db_path = db_path

    def db_path(self) -> Path:
        return self._db_path

    def root(self) -> Path:
        return self._db_path.parent


def _stub_the_harness(monkeypatch, settings):
    """Replace the pieces that measure anything with ones that do not."""
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "Store", FakeStore)
    monkeypatch.setattr(eval_runner, "run_evaluation", lambda *a, **k: "RESULT")
    monkeypatch.setattr(eval_report, "evaluation_payload", lambda results: {"channels": []})
    monkeypatch.setattr(eval_report, "render_all", lambda results: "# The document\n")
    monkeypatch.setattr(eval_report, "render", lambda result: "# The document\n")


def test_the_document_is_written_when_the_json_is_asked_for(tmp_path, monkeypatch):
    """Both outputs, from the flag combination the weekly job actually uses."""
    out = tmp_path / "results.md"
    json_out = tmp_path / "evaluation.json"
    _stub_the_harness(monkeypatch, FakeSettings(tmp_path / "store.sqlite"))

    code = cli.main([
        "eval", "--channel", "news", "--horizon", "1",
        "--out", str(out), "--json-out", str(json_out),
    ])

    assert code == 0
    assert out.exists(), "the document was asked for and was not written"
    assert "The document" in out.read_text(encoding="utf-8")
    assert json_out.exists()
    assert json_out.read_text(encoding="utf-8").strip() != ""


def test_the_json_is_written_when_the_document_is_asked_for(tmp_path, monkeypatch):
    """The other way round, because the flag order should not matter."""
    out = tmp_path / "results.md"
    json_out = tmp_path / "evaluation.json"
    _stub_the_harness(monkeypatch, FakeSettings(tmp_path / "store.sqlite"))

    code = cli.main([
        "eval", "--channel", "news", "--horizon", "1",
        "--json-out", str(json_out), "--out", str(out),
    ])

    assert code == 0
    assert out.exists()
    assert json_out.exists()


def test_the_json_alone_still_writes_the_json(tmp_path, monkeypatch):
    """A run that asks for nothing but the JSON still produces it."""
    json_out = tmp_path / "evaluation.json"
    _stub_the_harness(monkeypatch, FakeSettings(tmp_path / "store.sqlite"))

    code = cli.main([
        "eval", "--channel", "news", "--horizon", "1",
        "--json-out", str(json_out),
    ])

    assert code == 0
    assert json_out.exists()
