# Catalyst Radar — Critical Review

**Project:** `donne4real/catalyst-radar` (local: `Minimax/catalyst-radar`)
**Reviewed:** 2026-12-13
**Reviewer:** Mirror (automated code/architecture review)
**Scope:** code quality, architecture, performance, UX, security, readiness

## 1. Executive summary

Catalyst Radar is a large, ambitious, and unusually well-documented daily batch pipeline
(≈17.3k LOC of Python across 58 modules, 34 test files, a static dashboard, a Cloudflare
cron worker, and a walk-forward evaluation harness). The design is coherent, the security
posture is good, and the measurement discipline (baselines, bootstrap, block permutation,
ablation) is the project's strongest asset.

**Overall verdict: B+ / portfolio-ready, not production-ready.** The code is readable and
modular, but the repository's *hygiene* is currently compromised: every working-tree file has
been converted to CRLF, producing a 74-file / ~171k-line phantom diff against `HEAD`, and
there is no `.gitattributes` or lockfile to prevent recurrence. That single issue dominates
the readiness score. Secondary gaps: dependency installation friction in modern Python
environments, a monolithic CLI, and limited failure visibility in the CI pipeline.

**Readiness rating:** 7/10 for a public portfolio artifact; 4/10 for "drop-in production use
by a third party."

## 2. Architecture assessment

Strengths:
- Clear layered pipeline: `ingest` → `dedupe` → `candidates` → `extract` → `score` → `join` →
  `publish`, with a SQLite store as the system of record (`storage.py`, 905 LOC).
- Two interchangeable extractors (Gemini vs. HF ZeroGPU) writing to one table makes the
  head-to-head ablation possible (`extract/providers/`).
- `jsonio.py` deliberately sanitises non-finite floats to `null` so browser `JSON.parse`
  cannot reject a whole document — a real, hard-won edge case.
- `secrets.py` keeps credentials out of the repo (env → key file under `~/.catalyst-radar`
  → HF cache), never prints them.
- Evaluation harness (`eval/`) separates systems (`SYS-FIXED/LEARNED/BOOSTED/SELECTIVE`) from
  baselines (`B0`–`B4`) with clustered bootstrap and weekly block permutation.

Weaknesses:
- `cli.py` is 1,208 lines and acts as a monolithic dispatcher; subcommands share ad-hoc
  argument wiring. A split into per-command modules would reduce merge conflicts.
- `storage.py` mixes schema, migration, and all data-access logic in one class; acceptable
  at this size but a bottleneck for parallel work.
- `DESIGN.md` is dated 5 Dec 2026 and describes an earlier phase ("COLLECTOR + EXTRACTION
  BUILT — evaluation harness to come"), while README/ROADMAP describe a far more advanced
  state. Documentation drift is a recurring risk.
- No `.gitattributes`; line-ending policy is implicit.

## 3. Code quality findings

| Severity | Finding | Location |
|---|---|---|
| Medium | `_migrate()` interpolates table/column identifiers into SQL via f-strings. Values are internal constants today, but this is a latent injection point if ever driven by config. | `storage.py:374-378` |
| Medium | `project_root()` assumes `src/catalyst_radar/config.py` is exactly two parents below root; breaks if the package is installed editable or relocated. | `config.py:14-16` |
| Medium | CLI is a single 1,208-line file with duplicated session/setup boilerplate. | `cli.py` |
| Low | `__pycache__/` and `src/catalyst_radar.egg-info/` are present in the tree (ignored but generated). | repo root |
| Low | `ERROR_STATUSES` defined in storage but error paths in ingest are stringly-typed. | `storage.py` |
| Low | Inconsistent `Path` vs `str` for cache dirs; many `Path(cache_dir) if cache_dir else None`. | `brief.py:163`, `setups.py:488` |

Positive: extensive docstrings, type hints, `from __future__ import annotations`, frozen
dataclasses, and clear module boundaries. Rate limiting, retries, and timeouts are consistently
applied to HTTP calls.

## 4. Security findings

- **No `shell=True`, no `eval`/`exec`, no `os.system`** anywhere in `src/`. Good.
- **SQL:** only the migration f-strings interpolate identifiers; all data queries use bound
  parameters. Good.
- **Secrets:** API keys read from env/key-file/HF cache and sent in headers, never in URLs or
  logs. Telegram token is placed in the URL path (standard for that API) but only from env.
- **XSS:** `site/app.js` builds DOM nodes rather than `innerHTML` (verified: zero
  `innerHTML`/`insertAdjacentHTML`/`document.write` usages). Good.
- **SSRF / open redirect:** `notify.py` posts to URLs taken from environment variables
  (`CATALYST_NTFY_URL`, `CATALYST_DISCORD_WEBHOOK`, `CATALYST_NOTIFY_URL`). These are
  operator-controlled, so risk is low, but there is no allow-list; a misconfigured secret
  could target an internal endpoint. Severity: Low.
- **Path traversal:** CLI `--out`/`--board`/`--index` accept arbitrary paths; local-only CLI,
  so not a remote risk. Severity: Low.
- **Dependency supply chain:** no pinned versions, no lockfile (`requirements.txt` is minimal).
  Severity: Medium.

## 5. Performance findings

- HTTP calls consistently set `timeout` (30–90s) and retry on 429/5xx; good.
- Rate limiter in Gemini extractor (`min_interval=0.35`) protects free-tier quotas.
- SQLite indexes exist on hot columns (articles seen/sig/pub, filings date/ticker, etc.).
- `_load_recent()` caches a 7-day window in memory; reasonable.
- Corpus JSONL append-only files grow unbounded; export/import round-trips in CI; no
  compaction. Medium-term concern but not blocking.
- `publish.py` (490+ LOC) does repeated file reads; potential I/O amplification but not measured.
- No async/concurrency beyond `--workers` in extraction; acceptable for batch.

## 6. UX findings

- Dashboard is static HTML + vanilla JS, no framework weight; good for low-bandwidth users
  (aligns with the teletriage/naija-news low-data ethos, though this is a finance tool).
- Freshness/stale-feed banner, plain-English BUY/WAIT/AVOID verdicts, position sizer in
  `localStorage` (browser-private) — thoughtful.
- No `innerHTML` reduces XSS risk but increases DOM boilerplate; maintainability trade-off.
- `USER-GUIDE.md` and on-site quick guide drawer lower onboarding friction.
- Dark mode and archive/search present per ROADMAP.

## 7. Testing & reliability

- 34 test modules, ~6.6k LOC; claims 355 tests. Coverage appears broad (storage, eval,
  publish, setups, market, guards, schema, ablation, sample).
- **Tests cannot be executed in this environment** without installing dependencies, and
  `pip install` is blocked by the externally-managed Python policy; no virtual environment
  is committed. This makes independent verification impossible without manual setup.
  Severity: Medium (CI uses `pip install -e .` on ubuntu-latest, so it works there).
- Many workflow steps use `continue-on-error: true`, so a broken extraction or MidCap sweep
  is silently swallowed; the failure alert only fires on job-level failure. Medium.
- The safety-net cron runs only on weekdays (`1-5`), leaving weekend gaps for the
  Cloudflare worker dispatch.

## 8. DevOps / deployment / readiness

- Deployment: Cloudflare Pages via `wrangler-action` in `daily-collect.yml`; cron scheduling
  offloaded to a DST-aware Cloudflare Worker (`cron-worker/`). Good adherence to the
  "Cloudflare only" policy.
- Concurrency group `daily-collection` with `cancel-in-progress: false` prevents overlap.
- Git hygiene issue (see below) is the dominant readiness blocker.
- No `.gitattributes` to enforce LF; no `pre-commit` hooks.
- `data/cache/` is gitignored but `*.sqlite` sidecars are covered.

## 9. Critical readiness issue: line-ending drift

**All working-tree files currently have CRLF line terminators, while `HEAD` stores LF.**
This makes `git diff` report every file as changed (74 files, ~171k insertions/deletions)
even though content is identical. Consequences:
- Noisy diffs obscure real changes.
- Risk of accidentally committing a 171k-line "line-ending" commit.
- Cross-platform contributor friction.

**Root cause:** editing on Windows/OneDrive without `.gitattributes` or `core.autocrlf` set.
**Fix:** add a `.gitattributes` with `* text=auto eol=lf`, renormalise once
(`git add --renormalize .`), and commit the normalisation as a single dedicated commit.

## 10. Recommendations (prioritised)

**P0 (do now)**
1. Add `.gitattributes` (`* text=auto eol=lf`) and renormalise line endings; commit as one
   isolated "chore: normalise line endings" commit.
2. Add a pinned lockfile (e.g. `requirements.lock` or `uv.lock`) and a `make setup`/setup
   script; document the venv creation in README.
3. Reconcile `DESIGN.md` with current state (dates, phase labels, test counts).

**P1 (next)**
4. Split `cli.py` into `cli/commands/*.py` to reduce monolith risk.
5. Add CI test gate: run `pytest` in `daily-collect.yml` (or a separate workflow) before deploy.
6. Reduce `continue-on-error: true` usage or surface failures in the morning alert; at minimum
   log which step failed.
7. Add an allow-list / validation for notify URLs (defence in depth).

**P2 (later)**
8. Compact/grow corpus JSONL with periodic pruning or sharding.
9. Add mypy/ruff configuration and a pre-commit hook.
10. Consider splitting `storage.py` into repository classes per aggregate.

## 11. Appendix — key files reviewed

`README.md`, `DESIGN.md`, `TRADING-RULES.md`, `USER-GUIDE.md`, `pyproject.toml`,
`.gitignore`, `.github/workflows/daily-collect.yml`, `config.py`, `pipeline.py`, `storage.py`,
`secrets.py`, `jsonio.py`, `notify.py`, `extract/providers/gemini.py`, `site/app.js`,
`site/index.html`, `cron-worker/src/index.js`. Metrics: 58 Python modules, 17,290 LOC,
34 test modules, 6,645 test LOC, 10 site files, 21 scripts.

---
*End of review.*

---

## 12. Actions taken (2026-12-13)

- Added `.gitattributes` (`* text=auto eol=lf`) and converted all tracked text files to LF;
  committed as `chore: normalise line endings (LF) and sync DESIGN.md status`.
- Reconciled `DESIGN.md` header/status with current project state.
- P0 #2 (pinned lockfile) and P1 items remain outstanding — lockfile could not be
  generated in this environment (externally-managed Python, no venv tooling).

## 13. P1 actions taken (2026-12-13)

- `notify.py`: added `_valid_http_url` and filtering of malformed/non-http(s) channel
  URLs in `_resolve_channels` (defence-in-depth against SSRF/misconfig).
- `daily-collect.yml`: install now includes `.[dev]` and a `Run test suite` step
  (`python -m pytest -q`) gates collection/deploy.
- P1 #4 (split `cli.py`) and #6 (surface per-step failures) remain open.

## 14. P1 actions taken (batch 2, 2026-12-13)

- Split `build_parser()` out of `cli.py` into new `cli_parser.py` (cli.py now
  re-exports it); reduces the monolithic CLI module.
- `daily-collect.yml`: added `id:` to non-fatal steps and a new
  `Surface non-fatal step failures` step (`if: always()`) that pages the
  configured channels when any of them fail.

## 15. P2 actions taken (2026-12-13)

- Added ruff + mypy configuration to `pyproject.toml` and a `.pre-commit-config.yaml`
  (trailing whitespace, end-of-file, yaml check, large files, ruff lint/format).
- P2 #8 (corpus compaction) and #10 (splitting `storage.py`) remain open as
  larger refactors.

## 16. P2 actions taken (batch 2, 2026-12-13)

- Added `corpus compact` command (and `--all`) to remove exact duplicate JSONL lines.
- Extracted `SCHEMA` constant into `storage_schema.py`, imported by `storage.py`.
