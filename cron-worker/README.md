# Catalyst Radar — Cloudflare Cron Trigger Worker

Triggers `.github/workflows/daily-collect.yml` via GitHub's `workflow_dispatch` API at exact US Eastern trading times, bypassing GitHub Actions' `schedule` cron queue lag (which frequently delivers crons 9–15 hours late).

## Schedule (Mon–Fri, `America/New_York`)
- **08:30 ET** — Pre-market Morning Action Board
- **09:10 ET** — Final pre-open live quotes & gap guard (20 min before opening bell)
- **16:20 ET** — Post-close return join & recap

`wrangler.toml` registers both EST (`UTC-5`) and EDT (`UTC-4`) UTC pairs, and `src/index.js` checks the exact `America/New_York` wall clock so each slot fires once year-round with zero Daylight Saving Time drift.

## Tests
```bash
node --test test/index.test.mjs
```

## Deploy & Secret Setup
```bash
cd cron-worker
npx wrangler deploy
npx wrangler secret put GH_DISPATCH_TOKEN
```
`GH_DISPATCH_TOKEN` should be a fine-grained GitHub Personal Access Token scoped **only** to `donne4real/catalyst-radar` with **Actions: Read and write** permission.
