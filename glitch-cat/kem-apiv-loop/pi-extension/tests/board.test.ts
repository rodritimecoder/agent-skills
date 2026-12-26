import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";

import kemTeamBoard from "../index.ts";
import { BoardOverlay } from "../overlay.ts";
import {
  buildBoardView,
  formatAge,
  formatPostTime,
  resolveSlug,
  resolveWidgetSlug,
  visibleEntries,
} from "../state.ts";
import { renderBoardLines, renderWidgetLines, type ThemeLike } from "../render.ts";
import { BoardWidget } from "../widget.ts";

const stripAnsi = (text: string) => text.replace(/\x1b\[[0-9;]*m/g, "");
const fakeTheme: ThemeLike = {
  fg: (_color, text) => `\x1b[36m${text}\x1b[0m`,
  bold: (text) => `\x1b[1m${text}\x1b[0m`,
};

let root = "";

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "kem-board-pi-"));
});

afterEach(() => {
  rmSync(root, { recursive: true, force: true });
});

function writePlan(slug: string, slices: string[], active = true): void {
  mkdirSync(join(root, ".apiv"), { recursive: true });
  writeFileSync(join(root, ".apiv", `${slug}.md`), `## Slices\n${slices.join("\n")}\n`, "utf-8");
  if (active) writeFileSync(join(root, ".apiv", "active"), `${slug}\n`, "utf-8");
}

function writeBoard(slug: string, entries: Array<Record<string, unknown>>): void {
  mkdirSync(join(root, ".apiv", slug), { recursive: true });
  writeFileSync(
    join(root, ".apiv", slug, "board.jsonl"),
    `${entries.map((entry) => JSON.stringify(entry)).join("\n")}\n`,
    "utf-8",
  );
}

function entry(
  seq: number,
  agent: string,
  text: string,
  options: { mentions?: string[]; done?: boolean; ts?: string } = {},
): Record<string, unknown> {
  return {
    seq,
    ts: options.ts ?? "2026-12-24T09:22:00+00:00",
    agent,
    mentions: options.mentions ?? [],
    done: options.done ?? false,
    text,
  };
}

function fixture(): void {
  writePlan("demo", [
    "- [x] 1. src/a.py — done",
    "- [ ] 2. src/b.py — todo",
    "- [ ] 3. src/c.py — doing",
  ]);
  writeBoard("demo", [
    entry(1, "lead", "@builder-a start S1 [S1]", { mentions: ["builder-a"] }),
    entry(2, "builder-a", "[done] [S1] green", { done: true }),
    entry(3, "builder-b", "[S2] active"),
    entry(4, "reviewer", "[S3] blocked on edge case"),
  ]);
}

test("resolves active run and falls back to newest plan for /board", () => {
  writePlan("demo", ["- [ ] 1. src/a.py"]);
  assert.equal(resolveSlug(root), "demo");
  assert.equal(resolveSlug(root, "demo"), "demo");
  assert.equal(resolveSlug(root, "../escape"), null);
  assert.equal(resolveSlug(root, "missing"), null);
  rmSync(join(root, ".apiv", "active"));
  writePlan("other", ["- [ ] 1. src/b.py"], false);
  assert.equal(resolveWidgetSlug(root), null);
  rmSync(join(root, ".apiv", "other.md"));
  assert.equal(resolveWidgetSlug(root), "demo");
  writePlan("extra", ["- [ ] 1. src/c.py"], false);
  assert.equal(resolveWidgetSlug(root), null);
});

test("derives kanban, roster, posts and message from board.jsonl + plan", () => {
  fixture();
  const view = buildBoardView(root, "demo");
  assert.equal(view.entries.length, 4);
  assert.equal(view.head, 4);
  assert.equal(view.totalUnits, 3);
  assert.equal(view.doneUnits, 1);
  assert.deepEqual(view.cols.check.map((card) => card.id), ["S1"]);
  assert.deepEqual(view.cols.doing.map((card) => card.id), ["S2"]);
  assert.deepEqual(view.cols.needs.map((card) => card.id), ["S3"]);
  assert.deepEqual(view.cols.todo.map((card) => card.id), []);
  const roster = Object.fromEntries(view.roster.map((row) => [row.name, row]));
  assert.equal(roster["builder-a"].state, "done");
  assert.equal(roster["builder-b"].state, "working");
  assert.equal(roster["reviewer"].state, "blocked");
  assert.equal(roster["lead"].state, "waiting");
  assert.equal(view.lastEntry?.seq, 4);
  assert.equal(view.statusKind, "error");
  assert.equal(formatPostTime("2026-12-24T09:22:00+00:00"), "09:22");
  assert.equal(formatAge("2026-12-24T09:22:00+00:00", Date.parse("2026-12-24T09:22:05+00:00")), "5s");
});

test("resolve and done posts move a slice out of needs", () => {
  writePlan("clean", ["- [ ] 1. src/a.py"]);
  writeBoard("clean", [
    entry(1, "builder-a", "[S1] blocked on fixture"),
    entry(2, "builder-a", "[S1] fixed fixture path"),
  ]);
  const open = buildBoardView(root, "clean");
  assert.equal(open.cols.needs.length, 0);
  assert.equal(open.cols.doing.length, 1);

  writeBoard("clean", [
    entry(1, "builder-a", "[S1] blocked on fixture"),
    entry(2, "builder-a", "[S1] fixed fixture path"),
    entry(3, "builder-a", "[done] [S1] green", { done: true }),
  ]);
  const closed = buildBoardView(root, "clean");
  assert.equal(closed.cols.needs.length, 0);
  assert.equal(closed.cols.doing.length, 0);
  assert.equal(closed.cols.check.length, 1);
});

test("overlay renders framed pi-console board and fits width/height", () => {
  fixture();
  const view = buildBoardView(root, "demo");
  const lines = renderBoardLines(
    view,
    { filterIdx: 0, follow: true, selectedSeq: 4, showMessage: true, showRoster: false },
    100,
    32,
    fakeTheme,
  );
  assert.ok(lines.length <= 32);
  for (const line of lines) {
    assert.equal(stripAnsi(line).length, 100);
  }
  const plain = lines.map(stripAnsi).join("\n");
  assert.match(plain, /Board demo · 4 posts/);
  assert.match(plain, /\[to do\]/);
  assert.match(plain, /\[needs you\]/);
  assert.match(plain, /\[doing\]/);
  assert.match(plain, /\[check\]/);
  assert.match(plain, /S1 · src\/a\.py — done/);
  assert.match(plain, /Roster · /);
  assert.match(plain, /Posts · 4 · from: anyone · to: anyone/);
  assert.match(plain, /Message · #4 reviewer → all/);
  assert.match(plain, /q close/);
  assert.match(plain, /team-board · head 4 · 4 messages/);

  const narrow = renderBoardLines(
    view,
    { filterIdx: 0, follow: false, selectedSeq: 4, showMessage: true, showRoster: true },
    68,
    24,
    fakeTheme,
  );
  assert.ok(narrow.length <= 24);
  for (const line of narrow) {
    assert.equal(stripAnsi(line).length, 68);
  }
  const narrowPlain = narrow.map(stripAnsi).join("\n");
  assert.match(narrowPlain, /member/);
  assert.match(narrowPlain, /reviewer/);
});

test("widget renders compact live summary and hides without a run", () => {
  fixture();
  const view = buildBoardView(root, "demo");
  const lines = renderWidgetLines(view, 100, fakeTheme);
  assert.equal(lines.length, 2);
  const plain = lines.map(stripAnsi).join("\n");
  assert.match(plain, /board demo · 1\/3 done · 1 blocked · 4 posts/);
  assert.match(plain, /to do 0/);
  assert.match(plain, /check 1 S1/);
  assert.match(plain, /\/board/);
  assert.deepEqual(renderWidgetLines(null, 100, fakeTheme), []);
});

test("overlay handles selection, follow, filter, roster, message and close keys", () => {
  fixture();
  let renders = 0;
  let closed = false;
  const overlay = new BoardOverlay({
    root,
    slug: "demo",
    theme: fakeTheme,
    tui: {
      requestRender: () => {
        renders += 1;
      },
      terminal: { rows: 32 },
    },
    done: () => {
      closed = true;
    },
    intervalMs: 60000,
  });
  try {
    assert.equal(overlay.ui.selectedSeq, 4);
    overlay.handleInput("\x1b[A");
    assert.equal(overlay.ui.selectedSeq, 3);
    assert.equal(overlay.ui.follow, false);
    overlay.handleInput("p");
    assert.equal(overlay.ui.filterIdx, 1);
    assert.equal(overlay.ui.selectedSeq, 4);
    assert.equal(visibleEntries(overlay.currentView.entries, overlay.ui.filterIdx).length, 1);
    overlay.handleInput("o");
    assert.equal(overlay.ui.showRoster, true);
    overlay.handleInput("\r");
    assert.equal(overlay.ui.showMessage, false);
    overlay.handleInput("f");
    assert.equal(overlay.ui.follow, true);
    overlay.handleInput("q");
    assert.equal(closed, true);
    assert.ok(renders >= 5);
  } finally {
    overlay.dispose();
  }
});

test("plugin registers /board command and session widget", async () => {
  fixture();
  const commands = new Map<string, { handler: (args: string, ctx: unknown) => Promise<void> }>();
  const events = new Map<string, Array<(event: unknown, ctx: unknown) => Promise<void>>>();
  const widgets: Array<unknown> = [];
  const pi = {
    registerCommand: (name: string, options: { handler: (args: string, ctx: unknown) => Promise<void> }) => {
      commands.set(name, options);
    },
    on: (name: string, handler: (event: unknown, ctx: unknown) => Promise<void>) => {
      const list = events.get(name) ?? [];
      list.push(handler);
      events.set(name, list);
    },
  };
  kemTeamBoard(pi as never);
  assert.ok(commands.has("board"));
  const ctx = {
    cwd: root,
    mode: "rpc",
    hasUI: true,
    ui: {
      setWidget: (_key: string, widget: unknown) => widgets.push(widget),
      notify: () => undefined,
    },
  };
  for (const handler of events.get("session_start") ?? []) await handler({}, ctx);
  assert.equal(widgets.length, 1);
  assert.equal(typeof widgets[0], "function");
  const fakeTui = {
    requestRender: () => undefined,
    terminal: { rows: 32 },
  };
  const widget = (widgets[0] as (tui: unknown, theme: unknown) => BoardWidget)(fakeTui, fakeTheme);
  assert.ok(widget instanceof BoardWidget);
  const rendered = widget.render(100);
  assert.match(stripAnsi(rendered.join("\n")), /board demo/);
  widget.dispose();
});
