import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

export const POST_LIMIT = 8;
export const LEAD_NAMES = new Set(["coordinator", "lead", "conductor", "orchestrator"]);
export const BLOCKER_WORDS = ["escalat", "blocked"];
export const RESOLVE_WORDS = ["fixed", "resolved", "pass"];
const RUN_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const SLICE_RE = /^\s*-\s*\[([ xX])\]\s+(.+)$/;

export interface BoardEntry {
  seq: number;
  ts: string;
  agent: string;
  mentions: string[];
  done: boolean;
  text: string;
}

export interface AgentInfo {
  agent: string;
  last_seq: number;
  last_ts: string;
  done: boolean;
}

export interface SliceInfo {
  done: boolean;
  text: string;
}

export interface KanbanCard {
  id: string;
  title: string;
  owner: string;
  seq: number;
  state: string;
}

export interface KanbanColumns {
  todo: KanbanCard[];
  needs: KanbanCard[];
  doing: KanbanCard[];
  check: KanbanCard[];
}

export interface RosterRow {
  name: string;
  state: string;
  kind: "wait" | "work" | "ok" | "needs";
  glyph: string;
  last: string;
  posts: number;
  now: string;
}

export type ColumnKey = keyof KanbanColumns;

export interface BoardView {
  root: string;
  slug: string;
  planPath: string;
  boardPath: string;
  head: number;
  entries: BoardEntry[];
  agents: AgentInfo[];
  slices: SliceInfo[];
  blockedAgents: Record<string, BoardEntry>;
  cols: KanbanColumns;
  doneUnits: number;
  totalUnits: number;
  unitLabel: "slices" | "agents";
  needsCount: number;
  doingCount: number;
  roster: RosterRow[];
  lastEntry: BoardEntry | null;
  lastTs: string;
  statusKind: "ok" | "error" | "idle";
}

export interface BoardFilter {
  label: string;
  test: (entry: BoardEntry) => boolean;
}

export const FILTERS: readonly BoardFilter[] = [
  { label: "anyone", test: () => true },
  {
    label: "needs",
    test: (entry) => BLOCKER_WORDS.some((word) => entry.text.toLowerCase().includes(word)),
  },
  { label: "done", test: (entry) => entry.done },
];

export function validRunName(name: string): boolean {
  return RUN_NAME_RE.test(name) && !name.includes("..");
}

function isBlockedText(text: string): boolean {
  const lowered = text.toLowerCase();
  return BLOCKER_WORDS.some((word) => lowered.includes(word));
}

export function parsePlanSlices(planPath: string): SliceInfo[] {
  if (!existsSync(planPath)) return [];
  let inSlices = false;
  const slices: SliceInfo[] = [];
  let content = "";
  try {
    content = readFileSync(planPath, "utf-8");
  } catch {
    return [];
  }
  for (const line of content.split(/\r?\n/)) {
    const stripped = line.trim();
    if (stripped.startsWith("## ")) {
      inSlices = stripped.toLowerCase() === "## slices";
      continue;
    }
    if (!inSlices) continue;
    const match = SLICE_RE.exec(line);
    if (!match) continue;
    slices.push({ done: match[1].toLowerCase() === "x", text: match[2].trim() });
  }
  return slices;
}

export function parseBoardEntries(boardPath: string): BoardEntry[] {
  if (!existsSync(boardPath)) return [];
  let content = "";
  try {
    content = readFileSync(boardPath, "utf-8");
  } catch {
    return [];
  }
  const entries: BoardEntry[] = [];
  for (const line of content.split(/\r?\n/)) {
    const raw = line.trim();
    if (!raw) continue;
    try {
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      if (!parsed || typeof parsed !== "object") continue;
      entries.push({
        seq: Number.isFinite(Number(parsed.seq)) ? Number(parsed.seq) : 0,
        ts: typeof parsed.ts === "string" ? parsed.ts : "",
        agent: typeof parsed.agent === "string" ? parsed.agent : "",
        mentions: Array.isArray(parsed.mentions)
          ? parsed.mentions.map((m) => String(m))
          : [],
        done: Boolean(parsed.done),
        text: typeof parsed.text === "string" ? parsed.text : "",
      });
    } catch {}
  }
  return entries;
}

export function readSnapshot(entries: BoardEntry[]): {
  head: number;
  agents: AgentInfo[];
} {
  let head = 0;
  const byAgent = new Map<string, AgentInfo>();
  for (const entry of entries) {
    if (entry.seq > head) head = entry.seq;
    const current = byAgent.get(entry.agent);
    if (!current) {
      byAgent.set(entry.agent, {
        agent: entry.agent,
        last_seq: entry.seq,
        last_ts: entry.ts,
        done: entry.done,
      });
      continue;
    }
    if (entry.seq >= current.last_seq) {
      current.last_seq = entry.seq;
      current.last_ts = entry.ts;
    }
    if (entry.done) current.done = true;
  }
  const agents = [...byAgent.keys()].sort().map((name) => byAgent.get(name)!);
  return { agents, head };
}

export function findBlockedAgents(entries: BoardEntry[]): Record<string, BoardEntry> {
  const blocked: Record<string, BoardEntry> = {};
  for (const entry of entries) {
    const agent = entry.agent.toLowerCase();
    if (entry.done) {
      delete blocked[agent];
    } else if (isBlockedText(entry.text)) {
      blocked[agent] = entry;
    }
  }
  return blocked;
}

export function matchSliceNumbers(text: string, totalSlices: number): number[] {
  const matched = new Set<number>();
  for (const pattern of [/\[s(\d+)\]/gi, /\bslice\s*(\d+)\b/gi]) {
    let match: RegExpExecArray | null;
    while ((match = pattern.exec(text)) !== null) {
      const num = Number.parseInt(match[1], 10);
      if (num >= 1 && num <= totalSlices) matched.add(num);
    }
  }
  return [...matched].sort((a, b) => a - b);
}

export function extractSliceLabel(text: string, num: number): [string, string] {
  let cleaned = text.replace(/^\s*\d+[.)]\s*/, "").trim();
  cleaned = cleaned.replace(/^\s*\[s\d+\]\s*/i, "").trim();
  cleaned = cleaned.replace(/^\s*slice\s*\d+\s*[:—-]\s*/i, "").trim();
  return [`S${num}`, cleaned || text.trim()];
}

export function buildKanbanColumns(
  slices: SliceInfo[],
  entries: BoardEntry[],
  agents: AgentInfo[],
  blockedAgents: Record<string, BoardEntry>,
): KanbanColumns {
  const cols: KanbanColumns = { todo: [], needs: [], doing: [], check: [] };
  if (slices.length > 0) {
    const stateByNum = new Map<
      number,
      { owner: string; seq: number; touched: boolean; blocked: boolean; doneMsg: boolean; note: string }
    >();
    for (let idx = 0; idx < slices.length; idx += 1) {
      stateByNum.set(idx + 1, {
        owner: "",
        seq: 0,
        touched: false,
        blocked: false,
        doneMsg: false,
        note: "",
      });
    }
    const blockedWithSlice = new Set<string>();
    for (const entry of entries) {
      const lowered = entry.text.toLowerCase();
      for (const num of matchSliceNumbers(entry.text, slices.length)) {
        const info = stateByNum.get(num)!;
        info.touched = true;
        info.seq = entry.seq;
        if (entry.agent) info.owner = entry.agent;
        if (entry.done) {
          info.doneMsg = true;
          info.blocked = false;
          info.note = "done";
        } else if (isBlockedText(entry.text)) {
          info.blocked = true;
          info.note = "blocked";
          blockedWithSlice.add(entry.agent.toLowerCase());
        } else if (RESOLVE_WORDS.some((word) => lowered.includes(word))) {
          info.blocked = false;
          info.note = "re-check";
        } else {
          info.note = "active";
        }
      }
      if (entry.done) blockedWithSlice.delete(entry.agent.toLowerCase());
    }
    slices.forEach((item, idx) => {
      const num = idx + 1;
      const info = stateByNum.get(num)!;
      const [cardId, title] = extractSliceLabel(item.text, num);
      let target: ColumnKey;
      if (item.done) target = "check";
      else if (info.blocked) target = "needs";
      else if (info.doneMsg) target = "check";
      else if (info.touched) target = "doing";
      else target = "todo";
      cols[target].push({
        id: cardId,
        title,
        owner: info.owner,
        seq: info.seq,
        state: info.note,
      });
    });
    for (const [agentKey, entry] of Object.entries(blockedAgents)) {
      if (blockedWithSlice.has(agentKey)) continue;
      cols.needs.push({
        id: "BLK",
        title: entry.text,
        owner: entry.agent,
        seq: entry.seq,
        state: "blocked",
      });
    }
    return cols;
  }

  for (const info of agents) {
    const agentKey = info.agent.toLowerCase();
    const card: KanbanCard = {
      id: "AGT",
      title: info.done ? "done" : "active",
      owner: info.agent,
      seq: info.last_seq,
      state: "",
    };
    if (info.done) {
      cols.check.push(card);
    } else if (agentKey in blockedAgents) {
      card.title = blockedAgents[agentKey].text || "blocked";
      card.state = "blocked";
      cols.needs.push(card);
    } else {
      cols.doing.push(card);
    }
  }
  return cols;
}

export function buildRoster(
  agents: AgentInfo[],
  entries: BoardEntry[],
  cols: KanbanColumns,
  blockedAgents: Record<string, BoardEntry>,
): RosterRow[] {
  const doingByOwner = new Map<string, string[]>();
  for (const card of cols.doing) {
    const owner = card.owner.toLowerCase();
    if (!owner) continue;
    const list = doingByOwner.get(owner) ?? [];
    list.push(card.title);
    doingByOwner.set(owner, list);
  }
  const postCounts = new Map<string, number>();
  for (const entry of entries) {
    const key = entry.agent.toLowerCase();
    postCounts.set(key, (postCounts.get(key) ?? 0) + 1);
  }
  const rows: RosterRow[] = [];
  for (const info of agents) {
    const name = info.agent;
    const key = name.toLowerCase();
    let state: string;
    let kind: RosterRow["kind"];
    let glyph: string;
    let now: string;
    if (key in blockedAgents) {
      state = "blocked";
      kind = "needs";
      glyph = "●";
      now = blockedAgents[key].text || "blocked";
    } else if (info.done) {
      state = "done";
      kind = "ok";
      glyph = "●";
      now = "done";
    } else if (key.includes("monitor")) {
      state = "rules";
      kind = "wait";
      glyph = "○";
      now = "rule-based · checks every 30s";
    } else if (doingByOwner.has(key)) {
      state = "working";
      kind = "work";
      glyph = "◐";
      now = (doingByOwner.get(key) ?? []).join(" · ");
    } else {
      state = "waiting";
      kind = "wait";
      glyph = "○";
      now = LEAD_NAMES.has(key) ? "parked until you or an @mention" : "parked";
    }
    rows.push({
      name,
      state,
      kind,
      glyph,
      last: info.last_seq > 0 ? `#${info.last_seq}` : "—",
      posts: postCounts.get(key) ?? 0,
      now,
    });
  }
  return rows;
}

export function postRoute(entry: BoardEntry): string {
  return entry.mentions.length > 0 ? entry.mentions.join(", ") : "all";
}

export function formatPostTime(ts: string): string {
  const date = new Date(ts);
  if (!Number.isFinite(date.getTime())) return "--:--";
  const hh = String(date.getUTCHours()).padStart(2, "0");
  const mm = String(date.getUTCMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function formatAge(ts: string, nowMs: number = Date.now()): string {
  const parsed = Date.parse(ts);
  if (!Number.isFinite(parsed)) return "—";
  const sec = Math.max(0, Math.floor((nowMs - parsed) / 1000));
  if (sec < 60) return `${sec}s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  return `${Math.floor(sec / 3600)}h`;
}

export function buildBoardView(root: string, slug: string): BoardView {
  const planPath = join(root, ".apiv", `${slug}.md`);
  const boardPath = join(root, ".apiv", slug, "board.jsonl");
  const entries = parseBoardEntries(boardPath);
  const slices = parsePlanSlices(planPath);
  const { head, agents } = readSnapshot(entries);
  const blockedAgents = findBlockedAgents(entries);
  const cols = buildKanbanColumns(slices, entries, agents, blockedAgents);
  const slicesMode = slices.length > 0;
  const totalUnits = slicesMode ? slices.length : agents.length;
  const doneUnits = slicesMode
    ? slices.filter((slice) => slice.done).length
    : agents.filter((agent) => agent.done).length;
  const needsCount = cols.needs.length;
  const doingCount = cols.doing.length;
  const roster = buildRoster(agents, entries, cols, blockedAgents);
  const lastEntry = entries.length > 0 ? entries[entries.length - 1] : null;
  let statusKind: BoardView["statusKind"] = "idle";
  if (Object.keys(blockedAgents).length > 0) statusKind = "error";
  else if (entries.length > 0 && (doingCount > 0 || (totalUnits > 0 && doneUnits === totalUnits))) {
    statusKind = "ok";
  }
  return {
    root,
    slug,
    planPath,
    boardPath,
    head,
    entries,
    agents,
    slices,
    blockedAgents,
    cols,
    doneUnits,
    totalUnits,
    unitLabel: slicesMode ? "slices" : "agents",
    needsCount,
    doingCount,
    roster,
    lastEntry,
    lastTs: lastEntry?.ts ?? "",
    statusKind,
  };
}

export function readActiveSlug(root: string): string | null {
  const activePath = join(root, ".apiv", "active");
  if (!existsSync(activePath)) return null;
  let name = "";
  try {
    name = readFileSync(activePath, "utf-8").trim();
  } catch {
    return null;
  }
  if (!name || !validRunName(name)) return null;
  if (!existsSync(join(root, ".apiv", `${name}.md`))) return null;
  return name;
}

export function listPlans(root: string): Array<{ name: string; mtime: number }> {
  const dir = join(root, ".apiv");
  if (!existsSync(dir)) return [];
  const plans: Array<{ name: string; mtime: number }> = [];
  for (const file of readdirSync(dir)) {
    if (!file.endsWith(".md")) continue;
    const name = file.slice(0, -3);
    if (!validRunName(name)) continue;
    try {
      plans.push({ name, mtime: statSync(join(dir, file)).mtimeMs });
    } catch {}
  }
  return plans.sort((a, b) => b.mtime - a.mtime);
}

export function resolveSlug(root: string, requested?: string): string | null {
  const wanted = (requested ?? "").trim();
  if (wanted) {
    if (!validRunName(wanted)) return null;
    if (!existsSync(join(root, ".apiv", `${wanted}.md`))) return null;
    return wanted;
  }
  const active = readActiveSlug(root);
  if (active) return active;
  return listPlans(root)[0]?.name ?? null;
}

export function resolveWidgetSlug(root: string): string | null {
  const active = readActiveSlug(root);
  if (active) return active;
  const plans = listPlans(root);
  return plans.length === 1 ? plans[0].name : null;
}

export function runSignature(root: string, slug: string): string {
  const paths = [
    join(root, ".apiv", "active"),
    join(root, ".apiv", `${slug}.md`),
    join(root, ".apiv", slug, "board.jsonl"),
  ];
  return paths
    .map((path) => {
      if (!existsSync(path)) return `${path}:missing`;
      try {
        const st = statSync(path);
        return `${path}:${st.mtimeMs}:${st.size}`;
      } catch {
        return `${path}:gone`;
      }
    })
    .join("|");
}

export function visibleEntries(entries: BoardEntry[], filterIdx: number): BoardEntry[] {
  const filter = FILTERS[filterIdx % FILTERS.length];
  return entries.filter((entry) => filter.test(entry));
}
