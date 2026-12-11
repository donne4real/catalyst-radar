const TARGET_ET_SLOTS = new Set(["08:30", "09:10", "16:20"]);
const WEEKDAYS = new Set(["Mon", "Tue", "Wed", "Thu", "Fri"]);

const etFormatter = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  weekday: "short",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function getEasternParts(date) {
  const parts = Object.fromEntries(
    etFormatter.formatToParts(date).map((p) => [p.type, p.value])
  );
  const hour = parts.hour === "24" ? "00" : parts.hour;
  return {
    weekday: parts.weekday,
    hhmm: `${hour}:${parts.minute}`,
  };
}

export function isTargetEasternSlot(date) {
  const { weekday, hhmm } = getEasternParts(date);
  return WEEKDAYS.has(weekday) && TARGET_ET_SLOTS.has(hhmm);
}

export async function dispatchWorkflow(env, fetchImpl = fetch) {
  const token = env.GH_DISPATCH_TOKEN;
  if (!token) {
    throw new Error("Missing GH_DISPATCH_TOKEN secret");
  }
  const owner = env.GITHUB_OWNER || "donne4real";
  const repo = env.GITHUB_REPO || "catalyst-radar";
  const workflow = env.GITHUB_WORKFLOW || "daily-collect.yml";
  const ref = env.GITHUB_REF || "main";

  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`;
  const resp = await fetchImpl(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "catalyst-radar-cron-worker/1.0",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref }),
  });

  if (!resp.ok) {
    const body = await resp.text().catch(() => "");
    throw new Error(`GitHub dispatch failed (${resp.status}): ${body}`);
  }
  return { status: resp.status, url, ref };
}

export default {
  async scheduled(controller, env, ctx) {
    const scheduledAt = new Date(controller.scheduledTime || Date.now());
    const { weekday, hhmm } = getEasternParts(scheduledAt);
    if (!isTargetEasternSlot(scheduledAt)) {
      console.log(
        `[catalyst-radar-cron] Skipping non-target ET slot ${weekday} ${hhmm} (cron=${controller.cron})`
      );
      return;
    }

    console.log(
      `[catalyst-radar-cron] Dispatching workflow for ${weekday} ${hhmm} ET (cron=${controller.cron})`
    );
    ctx.waitUntil(
      dispatchWorkflow(env).then((res) => {
        console.log(
          `[catalyst-radar-cron] Dispatched ${res.url} (ref=${res.ref}, HTTP ${res.status})`
        );
      })
    );
  },

  async fetch() {
    return new Response("catalyst-radar-cron: scheduled worker only\n", {
      status: 200,
      headers: { "content-type": "text/plain; charset=utf-8" },
    });
  },
};
