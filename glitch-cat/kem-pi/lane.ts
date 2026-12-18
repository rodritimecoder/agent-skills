/**
 * /lane — run the search-read-lane fixture as a control, from inside Pi.
 *
 * The lane is a regression test for retrieval: 15 notes, 5 questions, 4 arms.
 * A healthy run is lane 5/5 with 0 forbidden facts. Anything else is a red light.
 */
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { homedir } from "node:os";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const run = promisify(execFile);

const LANE =
  process.env.KEM_LANE ??
  join(homedir(), "src/my-agent-skills/glitch-cat/search-read-lane/lane.py");

type Report = {
  rows: unknown[];
  summary: Record<string, { pass: number; forbidden_total: number }>;
};

export default function lane(pi: ExtensionAPI) {
  pi.registerCommand("lane", {
    description: "Run the search-read-lane fixture control (5 questions, 4 arms)",
    handler: async (_args, ctx) => {
      let report: Report;
      try {
        const { stdout } = await run("python3", [LANE, "--json"], { maxBuffer: 4 * 1024 * 1024 });
        report = JSON.parse(stdout) as Report;
      } catch (err) {
        const e = err as { stdout?: string; message?: string };
        try {
          report = JSON.parse(e.stdout ?? "") as Report;
        } catch {
          ctx.ui.notify(`lane could not run: ${(e.message ?? String(err)).slice(0, 240)}`, "error");
          return;
        }
      }

      const lane = report.summary.lane;
      const total = report.rows.length;
      const healthy = lane.pass === total && lane.forbidden_total === 0;
      const line =
        `lane ${lane.pass}/${total} · forbidden ${lane.forbidden_total} · ` +
        `baseline ${report.summary.baseline.pass}/${total}`;
      ctx.ui.notify(line, healthy ? "info" : "error");
    },
  });
}
