"""Configuration loading: `config/settings.yaml` and the versioned universe snapshot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


def project_root() -> Path:
    """The repository root — `src/catalyst_radar/config.py` is two levels below it."""
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class UniverseEntry:
    ticker: str
    name: str


@dataclass(frozen=True)
class Settings:
    path: Path
    raw: dict

    @property
    def root(self) -> Path:
        return self.path.parent.parent

    @property
    def user_agent(self) -> str:
        # An env var wins, so the repo never has to carry a contact address.
        return os.environ.get("SEC_USER_AGENT") or self.raw["user_agent"]

    @property
    def sec(self) -> dict:
        return self.raw.get("sec", {})

    @property
    def gdelt(self) -> dict:
        return self.raw.get("gdelt", {})

    @property
    def storage(self) -> dict:
        return self.raw.get("storage", {})

    @property
    def forms(self) -> list[str]:
        return self.sec.get("forms", ["8-K", "8-K/A"])

    def db_path(self) -> Path:
        return self.root / self.storage.get("db_path", "data/catalyst.sqlite")

    def cache_dir(self) -> Path:
        return self.root / self.storage.get("cache_dir", "data/cache")

    def universe_path(self) -> Path:
        override = os.environ.get("CATALYST_UNIVERSE_FILE")
        if override:
            p = Path(override)
            return p if p.is_absolute() else self.root / p
        return self.root / self.raw.get("universe_file", "config/universe.txt")


def load_settings(path: Path | None = None) -> Settings:
    p = Path(path) if path else project_root() / "config" / "settings.yaml"
    if not p.exists():
        raise FileNotFoundError(f"settings file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return Settings(path=p, raw=raw)


def load_universe(path: Path | None = None) -> list[UniverseEntry]:
    """Read the versioned S&P 100 snapshot.

    Format is one `ticker<TAB>company name` per line; `#` starts a comment.
    """
    p = Path(path) if path else load_settings().universe_path()
    if not p.exists():
        raise FileNotFoundError(
            f"universe file not found: {p}. Run scripts/snapshot_universe.py to create it."
        )
    entries: list[UniverseEntry] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        ticker, name = parts[0].strip().upper(), parts[1].strip()
        if ticker and name:
            entries.append(UniverseEntry(ticker=ticker, name=name))
    return entries


def universe_as_of(path: Path | None = None) -> str:
    """The `as-of` date recorded in the snapshot header, or an empty string."""
    p = Path(path) if path else load_settings().universe_path()
    if not p.exists():
        return ""
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip().lower().startswith("# as-of:"):
            return line.split(":", 1)[1].strip()
    return ""
