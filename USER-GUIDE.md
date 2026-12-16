# Catalyst Radar — User Guide

> **Live Dashboard:** [radar.leyesapps.com](https://radar.leyesapps.com)  
> **Kill Rule & Portfolio Risk Caps:** [TRADING-RULES.md](TRADING-RULES.md) *(pre-registered 2026-12-10: max 5 open, max 2/sector, 5% heat cap, 100-trade forward kill rule)*  
> **Purpose:** A daily US stock catalyst scanner and decision board that turns raw SEC filings, insider buys, activist stakes, press-release wires, and financial news into a short, plain-English morning checklist with explicit risk levels and position sizing.  
> **Not financial advice:** Every card is a structured research dossier with primary source links so you can verify the facts yourself before placing any trade.

---

## 1. Your 5-Minute Morning Routine

Catalyst Radar refreshes automatically Monday–Friday at exact **08:30 ET** (pre-market), **09:10 ET** (final pre-open quotes & gap check), and **16:20 ET** (post-close wrap) via a DST-aware Cloudflare Worker Cron Trigger (`cron-worker/`). Check the **Freshness pill** at the top of the page first — if a red **STALE FEED WARNING** banner appears, do not trade off stale pre-market quotes until a fresh run finishes.

### Step 1 — Check the Market Regime Banner (top of page)
Look at the SPY backdrop first — it tells you how aggressive to be today:
- **🟢 Risk-On:** Broad market is in an uptrend with calm volatility. Standard position sizing applies.
- **🟡 Selective:** Mixed market trend or moderate volatility. Focus only on highest-conviction setups with strong volume.
- **🔴 Defensive:** Broad market is weak (below 20 & 50-day averages) or volatile. The system raises the score bar to qualify (`70/100` instead of `62/100`) and automatically flags **`0.5×` (half size)** on all setups.

### Step 2 — Check for Red "My Holdings Risk Alerts"
If you entered stocks you already own in the **Personal Trading Cockpit**, a crimson banner appears immediately below the regime bar whenever any of your holdings triggers:
- A **bearish / negative** catalyst,
- An **SEC dilution / share offering** filing (`S-3`, `424B5`, `424B3`, `S-1`, `F-3`), or
- A **sell-the-news live drop** (`-2.5%`+ on large-caps, or `-0.75× ATR` on high-volatility small-caps).

If a holding appears here, **do not average down blindly** — click the source link and review your stop-loss.

### Step 3 — Read the Plain-English Verdict on Each Card
Every card opens with a color-coded verdict telling you what the system is saying:

| Verdict Banner | What It Means |
|---|---|
| **🟢 BUY CANDIDATE · Standard / Half Size (0.5×)** | **Potential buy today.** Catalyst, source quality, liquidity, and price trend all align. Wait for the open to confirm the Entry Trigger, use the suggested share size, set your Stop, and aim for the 2:1 Target. |
| **🟢 BUY ON PULLBACK ONLY** | **Good news, but already spiked sharply.** Do **not** chase the opening jump — only buy if it pulls back and holds support/VWAP. |
| **🟡 WAIT / WATCH — Not Ready to Buy Yet** | **Do not buy yet.** Positive news, but something is missing (downtrend, light volume, mixed headlines, or dilution overhang). The card names the exact missing confirmation. |
| **🔴 STAY AWAY** | **Do not buy.** Negative news, guidance cut, regulatory probe, or dilutive share offering. |
| **🔴 HOLDING ALERT** *(for tickers in `My Holdings`)* | **Review your position / tighten stop.** One of your current holdings has bearish or dilution risk today. |
| **⚪ SKIP** | **Ignore.** Price recap ("shares rose 4%"), earnings call transcript, ex-dividend notice, or below the minimum liquidity floor (`$3` price / `$2M/day` volume / `$150M` market cap). |

### Step 4 — Verify the Top 1–3 Cards Before Buying (09:30–10:00 ET)
On any **Actionable Long** card you like:
1. **Read the Stage-2 Deep Catalyst Brief** (`Quality A / B / C`) — `Why Now`, `Main Risk`, and `Open Confirmation`.
2. **Click the primary source link** (SEC Form 4, 8-K/Exhibit 99.1, GlobeNewswire, or news headline) for a 15-second sanity check.
3. **Check the Sector Concentration Warning** (amber banner above tabs) — if 2+ Actionable Longs are in the same sector (e.g., two biotechs), split your risk budget rather than taking two full-sized correlated bets.
4. **Use the Suggested Position Size** (pre-calculated from your private account size and stop distance), check your open-position and heat caps in **My Actual Trades & Override Journal** (max 5 open / max 5% total portfolio heat), click **Log Trade / Override to My Journal** with a 1-line note, and enter your stop-loss order right after getting filled.

> The board now also publishes a **Risk Summary** (`risk_summary`): estimated total heat across actionable longs (5% × size multiplier per setup), an actionable count, and a `heat_warning` flag when the count exceeds 5 positions or estimated heat exceeds the 25% aggregate cap. Use it as a quick sanity check before logging trades.

---

## 2. How to Read Every Metric on a Card

| Label on Card | Plain-English Meaning | What Good Looks Like |
|---|---|---|
| **Score (`0–100`)** | Overall setup strength combining catalyst materiality, source tier, price trend, volume, and SEC signals. | `70+` in Defensive markets; `62+` in Risk-On / Selective. |
| **Quality (`A / B / C`)** | Stage-2 Gemini synthesis grade on the catalyst's ability to re-rate the stock. | `Grade A` = crisp, primary fundamental catalyst. |
| **Live (`premarket` / `regular` / `afterhours`)** | Real-time price and % change vs the last regular session close. | Flat to `+3%` constructive; watch for overextended spikes or sell-the-news drops. |
| **Last Close & Today's Move** | Most recent regular-session closing price and 1-day % move. | Constructive move without parabolic exhaustion. |
| **5d vs Market** | Stock's 5-day return minus SPY's 5-day return. | Positive (`+2%` or higher = relative strength leader). |
| **Price Trend** | Position relative to 20-day and 50-day moving averages (`uptrend`, `pullback`, `rebound`, `downtrend`). | `uptrend` or `pullback` above 50-day average. |
| **Volume vs Avg (RVOL)** | Trading volume vs 20-day normal volume. | `1.5×` or higher confirms real institutional demand. |
| **Daily Swing (ATR)** | Typical daily % range (`14-day Average True Range`). Used to place the `1.5× ATR` stop-loss outside normal daily noise. | `> 10%` flags high-volatility biotech/small-cap (`0.5×` size). |
| **Basis Points (bps)** | 1/100th of a percent (`100 bps = 1%`). Used for returns and slippage. | `+37.8 bps` ≈ +0.38%. |
| **Momentum (RSI)** | 14-day RSI (`0–100`). | `45–70` = healthy; `> 75` = overheated/stretched; `< 30` = oversold. |
| **`0.5× Size` badge** | Automatic risk reduction triggered when SPY is `Defensive` OR the stock's daily ATR exceeds `10%`. | Half your normal dollar risk per trade. |

---

## 3. Setting Up Your Personal Trading Cockpit

The **Personal Trading Cockpit** panel at the top of [radar.leyesapps.com](https://radar.leyesapps.com) is **100% private to your browser** (`localStorage`). Nothing you type is ever uploaded or saved to GitHub.

- **Account ($):** Your trading account size (e.g. `25000`).
- **Risk / Trade (%):** Maximum % of your account you are willing to lose if your stop-loss is hit (typical swing discipline: `0.5%` to `1.5%`).
- **Max Position (%):** Maximum % of your account allowed in any single stock (e.g. `15%`), preventing an oversized position on a low-volatility stock.
- **My Holdings:** Comma-separated tickers you currently own (e.g. `AAPL, NVDA, LUMN`). Triggers the top crimson **Holdings Risk Alert** banner if any gets bad news or dilution, and pins them to the top of every tab.
- **My Watchlist:** Comma-separated tickers you want pinned and filterable via the `My Watchlist / Holdings` pill.
- **Export JSON / Import JSON:** Back up your cockpit settings or copy them between your laptop and phone in one click.

### Server-Side Personal Watchlist (Optional)
If you want specific small-cap or custom tickers **always** monitored by the GitHub Actions collector (even before they file an SEC form), add them to [`config/my_watchlist.txt`](config/my_watchlist.txt):

```text
PLTR	Palantir Technologies
RKLB	Rocket Lab USA
HIMS	Hims & Hers Health
```

---

## 4. Filtering by Universe & Catalyst Type

Use the two filter pill rows above the cards to focus on your trading style:

- **Universe (`Cap Tier`):**
  - **Mega (S&P 100):** Largest liquid US leaders.
  - **Mid (S&P 400):** Mid-cap growth & cyclical stocks (`$2B–$18B`) — strong multi-day drift.
  - **Small / Discovery:** Market-wide US equities discovered live from SEC Form 4 open-market insider buys, Schedule 13D activists, 8-Ks, and GlobeNewswire/FDA releases (automatically gated by `Price ≥ $3`, `20d avg dollar vol ≥ $2M/day`, `Market Cap ≥ $150M`).
  - **My Watchlist / Holdings:** Only the tickers you track or own.
- **Signal:** Filter to `News`, `Primary Wire` (GlobeNewswire/FDA), `SEC 8-K / Ex-99.1`, `Form 4 Cluster` (insider open-market buys), or `13D Activist`.

---

## 5. Setting Up Morning Phone Push Alerts (Optional, 60 Seconds)

Catalyst Radar stays **silent on quiet days** and only pings your phone when at least one **Actionable Long** or **My Watchlist Risk Alert** fires.

### Option A — ntfy.sh (Fastest, Free, No Account Needed)
1. Install the **ntfy** app on iOS or Android.
2. Subscribe to a hard-to-guess private topic name, e.g. `leye-radar-8492x`.
3. In your GitHub repo (`donne4real/catalyst-radar`) → **Settings → Secrets and variables → Actions**, add a repository secret:
   - Name: `CATALYST_NTFY_URL`
   - Value: `https://ntfy.sh/leye-radar-8492x`

### Option B — Discord or Telegram
Add either of these sets of GitHub Actions secrets instead:
- **Discord:** `CATALYST_DISCORD_WEBHOOK` = your Discord channel's incoming webhook URL.
- **Telegram:** `CATALYST_TELEGRAM_BOT_TOKEN` + `CATALYST_TELEGRAM_CHAT_ID`.

---

## 6. Running On-Demand From Your Own Computer

To bypass any GitHub Actions cron delay and generate a fresh board at **08:15 ET** or **09:45 ET** locally:

```bash
python scripts/run_premarket.py           # full market-wide refresh + live quotes + Deep Brief
python scripts/run_premarket.py --quick   # fast refresh using recent prices + live quotes
catalyst-radar notify --dry-run           # preview what your morning push alert looks like
```

---

## 7. How to Read the Paper-Trade Ledger & Backtest Sections

Below the Morning Action Board, the dashboard keeps itself honest:
- **Simulated Paper-Trade Ledger:** Logs every Actionable Long automatically with realistic fills (next day's open `+5 bps`, intraday `1.5× ATR` stop-out, `2:1` target, or 5-day exit `-5 bps`), broken down **By Cap Tier** and **By Signal Source** so you can see which setups actually make money over time.
- **What the Measurement Says:** The 22-year walk-forward backtest (`2004–2019` train, `2020–2026` held-out test) comparing Catalyst Radar against five baselines (`B0`–`B4`), publishing nulls and wide confidence intervals transparently alongside positive findings.
