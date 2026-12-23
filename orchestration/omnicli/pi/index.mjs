import fs from "node:fs";
import { toCodemodeIdentifier } from "@earendil-works/pi-codemode";
import { checkFreshness, ensureBuilt, loadCatalog, searchSkillDocs, dbPath } from "../lib/catalog.mjs";
import { runTool } from "../lib/tool-exec.mjs";

export const NAMESPACE = Object.freeze({
  name: "omnicli",
  description: "Workstation CLI tools and skill-doc search",
});
export const SEARCH_SKILLS_TOOL = "search_skills";

export function normalizeInputSchema(raw) {
  if (!raw || typeof raw !== "object" || typeof raw.properties !== "object" || raw.properties === null || Array.isArray(raw.properties)) {
    return { type: "object", properties: {}, additionalProperties: true };
  }
  return {
    ...raw,
    type: "object",
    properties: raw.properties,
    required: Array.isArray(raw.required) ? raw.required : [],
    additionalProperties: Boolean(raw.additionalProperties ?? false),
  };
}

export function planRegistrations(tools) {
  const unique = new Map();
  for (const tool of tools || []) {
    if (tool && typeof tool.id === "string" && !unique.has(tool.id)) unique.set(tool.id, tool);
  }
  const used = new Set([SEARCH_SKILLS_TOOL]);
  const planned = [];
  for (const rawId of [...unique.keys()].sort()) {
    const base = toCodemodeIdentifier(rawId);
    let identifier = base;
    let suffix = 2;
    while (used.has(identifier)) identifier = `${base}_${suffix++}`;
    used.add(identifier);
    planned.push({ rawId, identifier, name: `${NAMESPACE.name}__${identifier}`, tool: unique.get(rawId) });
  }
  return planned;
}

export function registerCatalog(pi, catalog, { dbFile } = {}) {
  const enabled = (catalog.tools || []).filter((tool) => tool.enabled);
  for (const { rawId, name, tool } of planRegistrations(enabled)) {
    pi.registerTool({
      name,
      label: rawId,
      description: tool.summary || `Run workstation tool ${rawId}`,
      parameters: normalizeInputSchema(tool.contract?.inputSchema),
      exposure: "codemode",
      namespace: NAMESPACE,
      async execute(_toolCallId, params, signal) {
        const output = await runTool(tool, params ?? {}, { signal });
        return { content: [{ type: "text", text: output }], details: { tool: rawId } };
      },
    });
  }
  const skillsByName = new Map((catalog.skills || []).map((skill) => [skill.name, skill]));
  pi.registerTool({
    name: `${NAMESPACE.name}__${SEARCH_SKILLS_TOOL}`,
    label: "omnicli: search skills",
    description: "Search workstation SKILL.md documentation with FTS5; returns skill name, description and the SKILL.md path to read natively.",
    parameters: {
      type: "object",
      properties: {
        query: { type: "string", description: "Words to search for in skill documentation" },
        limit: { type: "integer", minimum: 1, maximum: 50 },
      },
      required: ["query"],
      additionalProperties: false,
    },
    exposure: "codemode",
    namespace: NAMESPACE,
    async execute(_toolCallId, params) {
      const query = params?.query;
      if (typeof query !== "string") throw new TypeError("omnicli search_skills expects a query string");
      const limit = params?.limit ?? 8;
      if (!Number.isInteger(limit) || limit <= 0) throw new TypeError("omnicli search_skills limit must be a positive integer");
      const hits = searchSkillDocs(query, { dbFile, limit }) ?? [];
      const results = hits.map((hit) => {
        const skill = skillsByName.get(hit.skill);
        return { name: hit.skill, description: skill?.description || "", location: hit.path };
      });
      return { content: [{ type: "text", text: JSON.stringify(results) }], details: { results } };
    },
  });
}

function notify(ctx, message, level) {
  if (typeof ctx?.ui?.notify === "function") ctx.ui.notify(message, level);
  else if (level === "error") console.error(message);
  else console.warn(message);
}

export async function startSession(pi, { dbFile = dbPath(), roots, ctx } = {}) {
  const startedAt = performance.now();
  if (!fs.existsSync(dbFile)) await ensureBuilt({ dbFile, roots, withContracts: true });
  else {
    const freshness = checkFreshness({ dbFile, roots });
    if (freshness.stale || !freshness.schema_version_ok) notify(ctx, "omnicli catalog is stale; run `omnicli index --rebuild`", "warning");
  }
  const catalog = loadCatalog({ dbFile, roots });
  registerCatalog(pi, catalog, { dbFile });
  return { elapsedMs: performance.now() - startedAt, catalog };
}

export default function omnicliExtension(pi, options = {}) {
  pi.on("session_start", async (_event, ctx) => {
    try {
      await startSession(pi, { ...options, ctx });
    } catch (error) {
      notify(ctx, `omnicli extension failed: ${error?.message ?? error}`, "error");
    }
  });
}
