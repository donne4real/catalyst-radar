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

    def my_watchlist_path(self) -> Path:
        override = os.environ.get("CATALYST_MY_WATCHLIST_FILE")
        if override:
            p = Path(override)
            return p if p.is_absolute() else self.root / p
        return self.root / self.raw.get("my_watchlist_file", "config/my_watchlist.txt")


def load_settings(path: Path | None = None) -> Settings:
    p = Path(path) if path else project_root() / "config" / "settings.yaml"
    if not p.exists():
        raise FileNotFoundError(f"settings file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return Settings(path=p, raw=raw)


def load_universe(path: Path | None = None) -> list[UniverseEntry]:
    """Read a versioned universe snapshot.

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


def load_my_watchlist(path: Path | None = None) -> list[UniverseEntry]:
    """Read personal priority tickers (`TICKER<TAB>Name` or bare `TICKER`)."""
    p = Path(path) if path else load_settings().my_watchlist_path()
    if not p.exists():
        return []
    entries: list[UniverseEntry] = []
    seen: set[str] = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            parts = line.split(None, 1)
        ticker = parts[0].strip().upper()
        name = parts[1].strip() if len(parts) >= 2 and parts[1].strip() else ticker
        if ticker and ticker not in seen:
            seen.add(ticker)
            entries.append(UniverseEntry(ticker=ticker, name=name))
    return entries


def load_combined_universe(
    settings: Settings | None = None,
    *,
    include_my_watchlist: bool = True,
) -> list[UniverseEntry]:
    """Load active universe merged with personal watchlist (deduplicated)."""
    cfg = settings or load_settings()
    entries = load_universe(cfg.universe_path())
    if not include_my_watchlist:
        return entries
    seen = {e.ticker.upper() for e in entries}
    for extra in load_my_watchlist(cfg.my_watchlist_path()):
        if extra.ticker.upper() not in seen:
            seen.add(extra.ticker.upper())
            entries.append(extra)
    return entries


def _ticker_set_from_file(path: Path) -> set[str]:
    if not path.exists():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tok = line.split("\t", 1)[0].split(None, 1)[0].strip().upper()
        if tok:
            out.add(tok)
    return out


def load_cap_tier_index(root: Path | None = None) -> dict[str, set[str]]:
    """Load S&P 100 / S&P 400 / S&P 900 ticker sets for fast cap-tier tagging."""
    base = Path(root) if root else project_root()
    cfg_dir = base / "config"
    sp100 = _ticker_set_from_file(cfg_dir / "universe.txt")
    sp400 = _ticker_set_from_file(cfg_dir / "universe-sp400.txt")
    sp900 = _ticker_set_from_file(cfg_dir / "universe-sp900.txt")
    return {"sp100": sp100, "sp400": sp400, "sp900": sp900}


def cap_tier_for(
    ticker: str,
    tier_index: dict[str, set[str]] | None = None,
    *,
    market_cap_usd: float | None = None,
) -> str:
    """Classify a ticker into `mega`, `large`, `mid`, `small`, or `discovery`."""
    sym = (ticker or "").strip().upper()
    if tier_index:
        if sym in tier_index.get("sp100", ()):
            return "mega"
        if sym in tier_index.get("sp400", ()):
            return "mid"
        if sym in tier_index.get("sp900", ()):
            return "large"
    if market_cap_usd is not None and market_cap_usd > 0:
        if market_cap_usd >= 50_000_000_000:
            return "mega"
        if market_cap_usd >= 10_000_000_000:
            return "large"
        if market_cap_usd >= 2_000_000_000:
            return "mid"
        return "small"
    return "discovery"


def universe_as_of(path: Path | None = None) -> str:
    """The `as-of` date recorded in the snapshot header, or an empty string."""
    p = Path(path) if path else load_settings().universe_path()
    if not p.exists():
        return ""
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip().lower().startswith("# as-of:"):
            return line.split(":", 1)[1].strip()
    return ""
