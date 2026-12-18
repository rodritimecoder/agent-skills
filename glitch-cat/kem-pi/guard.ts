/**
 * kem-guard — the "code that ALWAYS runs" leg of the Glitch Cat doctrine, for Pi.
 *
 * Three rules, all enforced before the tool executes:
 *   1. protected paths   — write/edit may not touch .git/, .env, .ssh/, node_modules/, .pi/
 *   2. destructive bash  — rm -rf, force-push, hard reset, git clean, sudo, 777 … needs a human
 *   3. commit stamp      — `git commit` without a `Verified-by:` trailer is refused
 *
 * Derived from Pi's own examples (`permission-gate.ts`, `protected-paths.ts`, `status-line.ts`)
 * so the UI is stock: ctx.ui dialogs, themed status line, /guard in the command palette.
 *
 * Source doctrine: glitch-cat/guard-hooks (reel DeMSV1jNYem) and glitch-cat/verification
 * (reel DgXrTEBAGWv — "nothing counts as done without proof it was checked").
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export type Decision = { block: true; reason: string } | { confirm: true; reason: string } | undefined;

/** write/edit may not touch these, even if the model is certain. */
export const PROTECTED = [".git/", ".env", ".ssh/", "node_modules/", ".pi/"];

/** bash patterns that need a human in the loop. */
export const DESTRUCTIVE: { re: RegExp; label: string }[] = [
  { re: /\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b/, label: "recursive force delete" },
  { re: /\bgit\s+push\b[^\n]*(--force\b|--force-with-lease\b|\s-f\b)/, label: "force push" },
  { re: /\bgit\s+reset\s+--hard\b/, label: "hard reset" },
  { re: /\bgit\s+clean\b[^\n]*-[a-zA-Z]*[fdx]/, label: "git clean" },
  { re: /\bsudo\b/, label: "sudo" },
  { re: /\bchmod\b[^\n]*\b777\b/, label: "chmod 777" },
  { re: /\bchown\b[^\n]*\b777\b/, label: "chown 777" },
  { re: /\b(mkfs(\.\w+)?|shred)\b/, label: "filesystem destroy" },
  { re: /\bdd\b[^\n]*\bof=\/dev\//, label: "dd to a device" },
];

/** The commit rule from the verification stack: no proof, no commit. */
export const COMMIT_RE = /\bgit\s+commit\b/;
export const STAMP_RE = /\bVerified-by:\s*\S+/i;

/**
 * Pure decision function — no Pi types, no I/O, unit-testable.
 */
export function decide(toolName: string, input: Record<string, unknown>): Decision {
  if (toolName === "write" || toolName === "edit") {
    const path = String(input.path ?? "");
    const hit = PROTECTED.find((p) => path.includes(p));
    if (hit) return { block: true, reason: `path "${path}" is protected (${hit})` };
    return undefined;
  }

  if (toolName !== "bash") return undefined;

  const cmd = String(input.command ?? "");

  if (COMMIT_RE.test(cmd) && !STAMP_RE.test(cmd)) {
    return {
      block: true,
      reason: "commit refused: add a `Verified-by: <check you ran>` trailer to the message",
    };
  }

  const risky = DESTRUCTIVE.find((r) => r.re.test(cmd));
  if (risky) return { confirm: true, reason: risky.label };

  return undefined;
}

export default function kemGuard(pi: ExtensionAPI) {
  let blocked = 0;
  let allowed = 0;

  const paint = (ctx: { ui: { theme: { fg(c: string, s: string): string }; setStatus(k: string, s: string): void } }) => {
    const text = blocked ? `● kem-guard ${blocked} blocked` : "○ kem-guard";
    ctx.ui.setStatus("kem-guard", ctx.ui.theme.fg(blocked ? "accent" : "dim", text));
  };

  pi.on("session_start", async (_event, ctx) => paint(ctx));

  pi.on("tool_call", async (event, ctx) => {
    const d = decide(event.toolName, event.input as Record<string, unknown>);
    if (!d) return undefined;

    if ("block" in d) {
      blocked += 1;
      paint(ctx);
      ctx.ui.notify(`kem-guard: ${d.reason}`, "warning");
      return { block: true, reason: d.reason };
    }

    if (!ctx.hasUI) {
      blocked += 1;
      paint(ctx);
      return { block: true, reason: `${d.reason} — no UI available to confirm` };
    }

    const ok = await ctx.ui.confirm(`kem-guard: ${d.reason}`, "Allow this command?");
    if (!ok) {
      blocked += 1;
      paint(ctx);
      return { block: true, reason: "denied by operator" };
    }

    allowed += 1;
    paint(ctx);
    return undefined;
  });

  pi.registerCommand("guard", {
    description: "Show kem-guard rules and block counters",
    handler: async (_args, ctx) => {
      const lines = [
        `kem-guard — blocked ${blocked}, confirmed ${allowed}`,
        "",
        `protected paths: ${PROTECTED.join("  ")}`,
        "",
        ...DESTRUCTIVE.map((r) => `• ${r.label}`),
        "• git commit without Verified-by:",
      ];
      ctx.ui.notify(lines.join("\n"), "info");
    },
  });
}
