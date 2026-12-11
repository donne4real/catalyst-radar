import test from "node:test";
import assert from "node:assert/strict";
import worker, {
  getEasternParts,
  isTargetEasternSlot,
  dispatchWorkflow,
} from "../src/index.js";

test("EST (winter, UTC-5): fires on 08:30, 09:10, 16:20 ET and skips EDT twins", () => {
  // Dec 11, 2026 is a Friday in EST (UTC-5)
  assert.equal(isTargetEasternSlot(new Date("2026-12-11T13:30:00Z")), true); // 08:30 EST
  assert.equal(isTargetEasternSlot(new Date("2026-12-11T12:30:00Z")), false); // 07:30 EST (EDT twin)

  assert.equal(isTargetEasternSlot(new Date("2026-12-11T14:10:00Z")), true); // 09:10 EST
  assert.equal(isTargetEasternSlot(new Date("2026-12-11T13:10:00Z")), false); // 08:10 EST (EDT twin)

  assert.equal(isTargetEasternSlot(new Date("2026-12-11T21:20:00Z")), true); // 16:20 EST
  assert.equal(isTargetEasternSlot(new Date("2026-12-11T20:20:00Z")), false); // 15:20 EST (EDT twin)
});

test("EDT (summer, UTC-4): fires on 08:30, 09:10, 16:20 ET and skips EST twins", () => {
  // Jul 15, 2026 is a Wednesday in EDT (UTC-4)
  assert.equal(isTargetEasternSlot(new Date("2026-07-15T12:30:00Z")), true); // 08:30 EDT
  assert.equal(isTargetEasternSlot(new Date("2026-07-15T13:30:00Z")), false); // 09:30 EDT (EST twin)

  assert.equal(isTargetEasternSlot(new Date("2026-07-15T13:10:00Z")), true); // 09:10 EDT
  assert.equal(isTargetEasternSlot(new Date("2026-07-15T14:10:00Z")), false); // 10:10 EDT (EST twin)

  assert.equal(isTargetEasternSlot(new Date("2026-07-15T20:20:00Z")), true); // 16:20 EDT
  assert.equal(isTargetEasternSlot(new Date("2026-07-15T21:20:00Z")), false); // 17:20 EDT (EST twin)
});

test("Weekends never trigger", () => {
  // Dec 12, 2026 is Saturday
  assert.equal(isTargetEasternSlot(new Date("2026-12-12T13:30:00Z")), false);
  // Dec 13, 2026 is Sunday
  assert.equal(isTargetEasternSlot(new Date("2026-12-13T14:10:00Z")), false);
});

test("dispatchWorkflow posts correct GitHub workflow_dispatch request", async () => {
  let capturedUrl = null;
  let capturedOpts = null;
  const fakeFetch = async (url, opts) => {
    capturedUrl = url;
    capturedOpts = opts;
    return { ok: true, status: 204, text: async () => "" };
  };

  const res = await dispatchWorkflow(
    {
      GH_DISPATCH_TOKEN: "test-token",
      GITHUB_OWNER: "donne4real",
      GITHUB_REPO: "catalyst-radar",
      GITHUB_WORKFLOW: "daily-collect.yml",
      GITHUB_REF: "main",
    },
    fakeFetch
  );

  assert.equal(res.status, 204);
  assert.equal(
    capturedUrl,
    "https://api.github.com/repos/donne4real/catalyst-radar/actions/workflows/daily-collect.yml/dispatches"
  );
  assert.equal(capturedOpts.method, "POST");
  assert.equal(capturedOpts.headers.Authorization, "Bearer test-token");
  assert.equal(capturedOpts.body, JSON.stringify({ ref: "main" }));
});

test("dispatchWorkflow throws on missing token or non-2xx response", async () => {
  await assert.rejects(() => dispatchWorkflow({}), /Missing GH_DISPATCH_TOKEN/);
  await assert.rejects(
    () =>
      dispatchWorkflow(
        { GH_DISPATCH_TOKEN: "bad" },
        async () => ({ ok: false, status: 401, text: async () => "Bad credentials" })
      ),
    /GitHub dispatch failed \(401\)/
  );
});

test("scheduled handler skips non-target slot without touching fetch", async () => {
  const waited = [];
  await worker.scheduled(
    {
      cron: "30 12,13 * * 1-5",
      scheduledTime: Date.parse("2026-12-11T12:30:00Z"), // 07:30 EST -> skip
    },
    {},
    { waitUntil: (p) => waited.push(p) }
  );
  assert.equal(waited.length, 0);
  const parts = getEasternParts(new Date("2026-12-11T12:30:00Z"));
  assert.deepEqual(parts, { weekday: "Fri", hhmm: "07:30" });
});
