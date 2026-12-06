// kem-mode — inject the kem-mode preamble and JIT named skills/principles.
//
// Lives at ~/.config/opencode/plugins/kem-mode.js (symlink to this file).
// Source of truth: glitch-cat/kem-mode/opencode-plugin/kem-mode.js
//
// The work happens in `setup(ctx)`: hooks are registered there, so a
// `server(ctx)` stub that only exists to make the plugin load would silently
// never inject. There is no `server` export on purpose.
//
// Rules that matter:
//   - the MARKER is one literal, used by both the preamble and the guard
//   - injection is idempotent: a session/system part already carrying the marker is left alone
//   - JIT injection pulls up to 3 explicitly named principles or active Kem skills
//   - KEM_MODE_OFF=1 disables the plugin
//   - logging must never fail the agent run
//
// principle: a-gate-is-code-that-can-fail — changed: setup registers both the
// context and prompt hooks and the unit test executes them end-to-end.

import { createHash } from "node:crypto";
import { appendFile, mkdir, readdir, readFile, stat } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ID = "kem-mode";
const MARKER = "[kem mode]";
const MAX_JIT_ITEMS = 3;
// Budget, not a slice: the plugin injects the body as authored (the Agent Skills
// spec loads the whole SKILL.md on activation). These ceilings exist so growth is a
// deliberate act — tests/test_loader_budget.py fails when the corpus outgrows them.
const MAX_PRINCIPLE_CHARS = 4000;
const MAX_SKILL_CHARS = 10000;
const DEFAULT_EXCLUDED_SKILLS = new Set([
  "kem-mode",
  "design-tokens",
  "output-meter",
  "semantic-cache",
]);

const KEM_MODE_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));

const PREAMBLE = [
  `${MARKER} This session runs in kem mode: state decisions as principles, not vibes.`,
  "- Cite what you change: `principle: <slug> — changed: <decision>`, written where the choice was made.",
  '- Load a principle before leaning on it: `await tools.omnicli.exec({ script: \'console.log(readResource("kem-mode", "principles/<slug>.md"))\' })`.',
  "- Never claim done without a control run: run the check that can fail, against the change.",
].join("\n");

function skillsRoot() {
  return process.env.KEM_MODE_SKILLS_ROOT || dirname(KEM_MODE_ROOT);
}

function logPath() {
  return process.env.KEM_MODE_LOG || join(homedir(), ".local/share/kem-mode/injections.jsonl");
}

function escapeRegExp(text) {
  return String(text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function firstPrincipleMatch(userText, slug) {
  const joined = slug.split("-").map(escapeRegExp).join("[-\\s]+");
  const re = new RegExp(`(?<![A-Za-z0-9_-])${joined}(?![A-Za-z0-9_-])`, "i");
  const m = re.exec(userText);
  return m ? m.index : null;
}

function firstSkillMatch(userText, name) {
  const escaped = escapeRegExp(name);
  if (name.includes("-")) {
    const joined = name.split("-").map(escapeRegExp).join("[-\\s]+");
    const re = new RegExp(`(?<![A-Za-z0-9_-])${joined}(?![A-Za-z0-9_-])`, "i");
    const m = re.exec(userText);
    return m ? m.index : null;
  }

  // Single-word skills (e.g. "verification", "memory") require an explicit cue
  // so everyday prose ("memory leak", "email verification") does not inject.
  const cue = new RegExp(
    `(?<![A-Za-z0-9_/-])/${escaped}(?![A-Za-z0-9_-])` +
      `|\`${escaped}\`` +
      `|\\b(?:use|run|load|apply|with|invoke)\\s+(?:the\\s+)?${escaped}\\b` +
      `|\\b${escaped}\\s+skill\\b`,
    "i",
  );
  const m = cue.exec(userText);
  return m ? m.index : null;
}

async function resolveJitTargets(userText) {
  if (typeof userText !== "string" || !userText.trim()) return [];

  const hits = [];

  try {
    const principlesDir = join(KEM_MODE_ROOT, "principles");
    const entries = (await readdir(principlesDir)).filter(
      (name) => name.endsWith(".md") && name !== "INDEX.md",
    );
    entries.sort();
    for (const filename of entries) {
      const slug = filename.slice(0, -3);
      const pos = firstPrincipleMatch(userText, slug);
      if (pos === null) continue;
      try {
        const raw = (await readFile(join(principlesDir, filename), "utf8")).trim();
        const body = raw;
        const text = `${MARKER.slice(0, -1)}:principle:${slug}]\n${body}`;
        hits.push({ pos, kind: `principle:${slug}`, name: slug, text });
      } catch {
        // Ignore unreadable files.
      }
    }
  } catch {
    // Principles directory absent or unreadable.
  }

  try {
    const root = skillsRoot();
    const customRoot = Boolean(process.env.KEM_MODE_SKILLS_ROOT);
    const excluded = customRoot ? new Set(["kem-mode"]) : DEFAULT_EXCLUDED_SKILLS;
    const dirs = (await readdir(root)).sort();
    for (const name of dirs) {
      if (excluded.has(name)) continue;
      const skillDir = join(root, name);
      try {
        if (!(await stat(skillDir)).isDirectory()) continue;
      } catch {
        continue;
      }
      const pos = firstSkillMatch(userText, name);
      if (pos === null) continue;
      const skillPath = join(skillDir, "SKILL.md");
      try {
        const raw = (await readFile(skillPath, "utf8")).trim();
        const body = raw;
        const text = `${MARKER.slice(0, -1)}:skill:${name}]\n${body}`;
        hits.push({ pos, kind: `skill:${name}`, name, text });
      } catch {
        // Not a skill directory or unreadable SKILL.md.
      }
    }
  } catch {
    // Skills root absent or unreadable.
  }

  hits.sort((a, b) => a.pos - b.pos || a.kind.localeCompare(b.kind));
  const results = [];
  const seen = new Set();
  for (const hit of hits) {
    if (seen.has(hit.kind)) continue;
    seen.add(hit.kind);
    results.push(hit);
    if (results.length >= MAX_JIT_ITEMS) break;
  }
  return results;
}

function extractFallbackUserText(messages) {
  if (!Array.isArray(messages)) return "";
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    const role = msg?.role || msg?.info?.role;
    if (role !== "user") continue;
    if (typeof msg?.text === "string" && msg.text.trim()) return msg.text;
    if (typeof msg?.content === "string" && msg.content.trim()) return msg.content;
    if (Array.isArray(msg?.parts)) {
      const joined = msg.parts
        .map((p) => (typeof p?.text === "string" ? p.text : ""))
        .filter(Boolean)
        .join("\n");
      if (joined.trim()) return joined;
    }
    if (Array.isArray(msg?.content)) {
      const joined = msg.content
        .map((p) => (typeof p?.text === "string" ? p.text : ""))
        .filter(Boolean)
        .join("\n");
      if (joined.trim()) return joined;
    }
  }
  return "";
}

async function logInjection(row) {
  try {
    const file = logPath();
    await mkdir(dirname(file), { recursive: true });
    await appendFile(
      file,
      JSON.stringify({ ts: new Date().toISOString(), marker: MARKER, harness: "opencode", ...row }) +
        "\n",
      "utf8",
    );
  } catch {
    // Observability must never break the context hook.
  }
}

export default {
  id: ID,

  async setup(ctx) {
    // One preamble log line per plugin process, not per request. The context
    // hook fires on every model call, so logging each one grew the file
    // unbounded. JIT injections log once per (session, message, kind).
    let loggedPreamble = false;
    const promptsBySession = new Map();
    const loggedJit = new Set();

    try {
      await ctx.session.hook("prompt", (event) => {
        if (process.env.KEM_MODE_OFF === "1") return;
        const sid = String(event?.sessionID || event?.sessionId || "global");
        const text = typeof event?.prompt?.text === "string" ? event.prompt.text : "";
        const messageID = String(event?.messageID || event?.messageId || "");
        if (promptsBySession.size > 200) {
          const oldest = promptsBySession.keys().next().value;
          if (oldest !== undefined) promptsBySession.delete(oldest);
        }
        promptsBySession.set(sid, { text, messageID });
      });
    } catch {
      // Harnesses/mocks that do not support "prompt" still keep "context" active.
    }

    await ctx.session.hook("context", async (event) => {
      if (process.env.KEM_MODE_OFF === "1") return;

      const system = event?.system;
      if (!Array.isArray(system)) return;

      if (!system.some((part) => typeof part?.text === "string" && part.text.includes(MARKER))) {
        system.push({ type: "text", text: PREAMBLE });
        if (!loggedPreamble) {
          loggedPreamble = true;
          await logInjection({ kind: "preamble" });
        }
      }

      const sid = String(event?.sessionID || event?.sessionId || "global");
      const captured = promptsBySession.get(sid);
      const userText = captured?.text || extractFallbackUserText(event?.messages);
      if (!userText) return;

      const targets = await resolveJitTargets(userText);
      if (!targets.length) return;

      const textHash = createHash("sha256").update(userText.trim()).digest("hex").slice(0, 12);
      const msgKey = captured?.messageID || textHash;

      for (const target of targets) {
        const prefix = `${MARKER.slice(0, -1)}:${target.kind}]`;
        if (!system.some((part) => typeof part?.text === "string" && part.text.includes(prefix))) {
          system.push({ type: "text", text: target.text });
        }
        const dedupeKey = `${sid}:${msgKey}:${target.kind}`;
        if (!loggedJit.has(dedupeKey)) {
          if (loggedJit.size > 1000) loggedJit.clear();
          loggedJit.add(dedupeKey);
          await logInjection({ session: sid, kind: target.kind });
        }
      }
    });
  },
};
