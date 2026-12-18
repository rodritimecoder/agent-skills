// output-meter - advisory filler feedback loop (OpenCode V2 plugin).
//
// session.idle  -> score the reply that just finished, write per-session score
// context hook  -> inject the previous reply's violations on the next turn
//
// Mechanism (vault artefact 13 "STE, Tested", reel DclKZARteCP):
//   "Stop hook: score the reply that just finished ... Never blocks, prints
//    nothing." / "Every reply scored and fed into the next one."
//
// Safety: opt-in only (marker file required, default off), advisory only, and
// fail-open everywhere - no python, no marker, or a thrown hook is a no-op.
// All scoring/state logic lives in output_meter.py; this file is just wiring.

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const METER = join(SKILL_ROOT, "output_meter.py");
const MARKER = ".output-meter-enabled";
const MAX_LAST = 20000;

function rootOf(ctx) {
  return ctx?.location?.directory || process.cwd();
}

function enabled(root) {
  return existsSync(join(root, process.env.OUTPUT_METER_MARKER || MARKER));
}

function sessionOf(obj) {
  return obj?.sessionID || obj?.sessionId || null;
}

function run(args, input) {
  const res = spawnSync("python3", [METER, ...args], {
    encoding: "utf8",
    input: input || "",
    timeout: 10000,
  });
  if (res.error || res.status !== 0) return null;
  try {
    return JSON.parse(res.stdout);
  } catch {
    return null;
  }
}

export async function setup(ctx) {
  if (process.env.OUTPUT_METER === "0") return () => {};
  const root = rootOf(ctx);
  const registrations = [];
  const lastBySession = new Map();

  // 1. Next-turn advisory: inject last reply's violations into context.
  if (ctx?.session?.hook) {
    registrations.push(
      await ctx.session.hook("context", (event) => {
        try {
          const sid = sessionOf(event);
          if (!sid || !enabled(root) || !Array.isArray(event.system)) return;
          const result = run(["context", "--session", sid, "--root", root]);
          if (result?.injection) {
            event.system.push({ type: "text", text: result.injection });
          }
        } catch {
          // advisory loop must never fail the turn
        }
      }),
    );
  }

  // 2. Capture the last assistant text, then score it on session.idle.
  let controller;
  if (ctx?.event?.subscribe) {
    controller = new AbortController();
    (async () => {
      try {
        for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
          if (controller.signal.aborted) break;
          try {
            const type = event?.type;
            const data = event?.data || event?.properties || {};
            const sid = sessionOf(data) || sessionOf(event);
            if (!sid) continue;

            if (type === "message.part.updated" || type === "message.updated") {
              const part = data.part || {};
              const role = data.info?.role || data.message?.role || part.role;
              if (part.type === "text" && typeof part.text === "string" && role !== "user") {
                lastBySession.set(sid, part.text.slice(-MAX_LAST));
              }
            }

            if (type === "session.idle" && enabled(root)) {
              run(
                ["idle", "--session", sid, "--root", root],
                lastBySession.get(sid) || "",
              );
              lastBySession.delete(sid);
            }
          } catch {
            // every event is isolated: one bad payload cannot kill the loop
          }
        }
      } catch {
        // event-stream shutdown on unload is normal
      }
    })();
  }

  return () => {
    try {
      controller?.abort();
    } catch {}
    for (const reg of registrations) {
      try {
        reg?.dispose?.();
      } catch {}
    }
  };
}

function Server() {
  return () => {};
}

export default {
  id: "output-meter",
  server: Server,
  setup,
};
