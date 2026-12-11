# Catalyst Radar — Pre-Registered Kill Rule & Portfolio Risk Caps

**Effective & Pre-Registered Date:** 2026-12-10  
**Owner:** Personal trading operating manual for `radar.leyesapps.com`  
**Principle:** Define the pass mark, risk limits, and kill criteria *before* committing real capital — never move the goalposts after seeing results.

---

## 1. Pre-Registered Kill Rule (Forward-Audit Gate)

Backtests prove a hypothesis is worth testing; only forward out-of-sample trades prove it survives live fills. Both the automated **Paper-Trade Ledger** (`site/data/paper.json`) and my personal **My Actual Trades Journal** are judged against these pre-committed thresholds:

| Checkpoint | Minimum Sample | Pass Bar (Keep Running) | Kill / Redesign Trigger |
|---|---|---|---|
| **Checkpoint A — Paper Promotion** | **100 closed paper trades** (or 60 trading days, whichever comes later) | Net excess vs SPY `>= +20 bps` (after 10 bps round-trip slippage) **AND** beat-SPY rate `>= 50%` **AND** sector/beta-adjusted excess `>= +10 bps` | Net excess vs SPY `< +10 bps` **OR** sector/beta-adjusted excess `<= 0 bps` → **do not scale real capital**; redesign or retire |
| **Checkpoint B — Live Capital Review** | Every **50 closed actual trades** (or quarterly) | Actual net excess vs SPY `>= +15 bps` **AND** max rolling drawdown `< 10%` | Actual net excess `< 0 bps` over 50+ closed trades **OR** rolling drawdown `>= 10%` → **pause live trading immediately**, revert to paper-only, and audit overrides |
| **Signal-Integrity Gate** | Re-checked weekly via `eval` | Date-shift placebo collapses near `0 bps` and real `SYS-SELECTIVE` beats sector/beta benchmark | If placebo matches or beats real signal, halt reliance on the model immediately |

---

## 2. Hard Portfolio Exposure Caps

Every individual card on the board computes a single-trade position size. The portfolio-level rules below **override** individual cards whenever they collide:

| Risk Control | Hard Cap | Enforcement |
|---|---|---|
| **Max concurrent open positions** | **5 open positions** | Never open a 6th idea while 5 are open. If a Grade A setup appears, either pass or close the weakest open position first. |
| **Max sector concentration** | **2 open positions per GICS sector** | Even if 4 Biotech or 4 Tech setups qualify on the same morning, cap total open exposure in any single sector at 2 names. |
| **Max risk per trade** | **1.0% of account equity** (normal) / **0.5% (`0.5×` badge)** in `Defensive` SPY regime or `> 10%` daily ATR small-cap/biotech | Sized strictly from `Entry − Stop` (`~1.5× ATR` stop). Never widen a stop after entry. |
| **Max total open portfolio heat** | **5.0% of account equity** | Sum of `(Entry − Stop) × Shares` across all open positions must stay `<= 5.0%` of account equity (so even a simultaneous gap-through stop-out across all 5 names is survivable). |
| **Max capital in one stock** | **15% of account equity** (10% for Small-Cap / Discovery tier) | Prevents tight-stop mega-caps from turning into oversized single-name bets. |

---

## 3. Drawdown Circuit Breakers

| Trigger (Rolling 30-Day Account Equity) | Mandatory Action |
|---|---|
| **Down `-5.0%` from 30-day peak** | Cut per-trade risk in half (`0.5%` max, `0.25%` on `0.5×` cards) and cap open positions at **3** until equity recovers half the drawdown. |
| **Down `-8.0%` from 30-day peak** | **Hard pause:** stop opening new live trades for **10 trading days**. Run paper-only and audit every trade in the Override Journal (model losses vs human override losses). |
| **Down `-10.0%` cumulative** | **Kill rule triggered:** halt live execution until a full post-mortem and re-validation on fresh forward paper trades passes Checkpoint A again. |

---

## 4. Feed Freshness & Execution Rules

1. **No trading off stale data:** If the top freshness banner shows **STALE** (`> 4 hours` old during `08:45–17:00 ET`), treat pre-market prices and gap guards as invalid until a fresh run completes.
2. **No blind market orders at 09:30:00 ET:** Confirm the entry trigger after opening volatility settles (first 5–15 minutes); respect every `EXTENDED` / `WAIT FOR PULLBACK` and `SELL THE NEWS` warning.
3. **Hard dilution veto:** Never buy a long setup flagged with active `S-3` / `424B5` / `S-1` share-offering dilution.
4. **Stop-loss enters with the order:** Place the hard stop immediately after fill — never convert a short-term catalyst swing (5–15 trading days) into an accidental long-term bag-hold.

---

## 5. Second Ledger — Actual Trades & Override Discipline

The automated **Paper-Trade Ledger** measures the mechanical system. My browser-private **My Actual Trades & Override Journal** (in the Personal Trading Cockpit on `radar.leyesapps.com`) tracks my real fills and decisions:

- Log every real fill **and** every intentional skip of an Actionable Long setup.
- Tag each entry as **Followed Plan** or **Override** (`Skipped`, `Sized Down`, `Sized Up`, `Early Exit`, `Custom Entry`) with a **1-line reason written at the time of the decision** (never retroactively).
- After 30+ logged trades, compare **Followed Plan** vs **Override** average R-multiple: keep overrides only if they demonstrably improve results.

---

*Pre-registered and dated `2026-12-10`. Any change to these thresholds must be appended as a dated revision below — never silently edited.*
