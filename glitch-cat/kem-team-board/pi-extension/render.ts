import {
  FILTERS,
  POST_LIMIT,
  formatAge,
  formatPostTime,
  postRoute,
  visibleEntries,
  type BoardEntry,
  type BoardView,
  type ColumnKey,
} from "./state.ts";

export type FgColor =
  | "accent"
  | "success"
  | "error"
  | "warning"
  | "muted"
  | "dim"
  | "text"
  | "border"
  | "borderMuted";

export interface ThemeLike {
  fg(color: FgColor, text: string): string;
  bold?(text: string): string;
}

export interface BoardUiState {
  filterIdx: number;
  follow: boolean;
  selectedSeq: number;
  showMessage: boolean;
  showRoster: boolean;
}

interface Seg {
  text: string;
  fg?: FgColor;
  bold?: boolean;
}

const COLUMN_META: ReadonlyArray<{
  key: ColumnKey;
  label: string;
  glyph: string;
  fg: FgColor;
}> = [
  { key: "todo", label: "to do", glyph: "○", fg: "dim" },
  { key: "needs", label: "needs you", glyph: "●", fg: "error" },
  { key: "doing", label: "doing", glyph: "◐", fg: "warning" },
  { key: "check", label: "check", glyph: "●", fg: "success" },
];

const ROSTER_FG: Record<string, FgColor> = {
  wait: "dim",
  work: "warning",
  ok: "success",
  needs: "error",
};

const MAX_CARDS_PER_COLUMN = 4;

export function plainLength(text: string): number {
  return text.length;
}

export function truncatePlain(text: string, width: number): string {
  if (width <= 0) return "";
  if (text.length <= width) return text;
  return width <= 1 ? text.slice(0, width) : `${text.slice(0, width - 1)}…`;
}

export function truncateSegs(segs: Seg[], width: number): Seg[] {
  const out: Seg[] = [];
  let remaining = Math.max(0, width);
  for (const seg of segs) {
    if (remaining <= 0) break;
    if (seg.text.length <= remaining) {
      out.push(seg);
      remaining -= seg.text.length;
      continue;
    }
    const sliced = remaining <= 1 ? seg.text.slice(0, remaining) : `${seg.text.slice(0, remaining - 1)}…`;
    out.push({ ...seg, text: sliced });
    remaining = 0;
  }
  return out;
}

function segsLength(segs: Seg[]): number {
  return segs.reduce((sum, seg) => sum + seg.text.length, 0);
}

function styleSegs(segs: Seg[], theme: ThemeLike): string {
  let out = "";
  for (const seg of segs) {
    let text = seg.text;
    if (seg.fg) text = theme.fg(seg.fg, text);
    if (seg.bold && typeof theme.bold === "function") text = theme.bold(text);
    out += text;
  }
  return out;
}

export function lineFrom(segs: Seg[], width: number, theme: ThemeLike): string {
  const clipped = truncateSegs(segs, width);
  const pad = Math.max(0, width - segsLength(clipped));
  return `${styleSegs(clipped, theme)}${" ".repeat(pad)}`;
}

export function sidesLine(
  left: Seg[],
  right: Seg[],
  width: number,
  theme: ThemeLike,
): string {
  let rightPlain = segsLength(right);
  let rightSegs = right;
  if (rightPlain > width) {
    rightSegs = truncateSegs(right, width);
    rightPlain = segsLength(rightSegs);
  }
  const gapMin = rightPlain > 0 && width - rightPlain > 0 ? 1 : 0;
  let leftSegs = left;
  if (segsLength(leftSegs) + rightPlain + gapMin > width) {
    leftSegs = truncateSegs(leftSegs, Math.max(0, width - rightPlain - gapMin));
  }
  const gap = Math.max(0, width - segsLength(leftSegs) - rightPlain);
  return `${styleSegs(leftSegs, theme)}${" ".repeat(gap)}${styleSegs(rightSegs, theme)}`;
}

export function wrapText(
  text: string,
  width: number,
  maxLines: number,
): { lines: string[]; truncated: boolean } {
  const usable = Math.max(1, width);
  const lines: string[] = [];
  for (const paragraph of text.split(/\r?\n/)) {
    if (!paragraph) {
      lines.push("");
      continue;
    }
    let current = "";
    for (const word of paragraph.split(/\s+/)) {
      let token = word;
      while (token.length > usable) {
        if (current) {
          lines.push(current);
          current = "";
        }
        lines.push(token.slice(0, usable));
        token = token.slice(usable);
      }
      if (!token) continue;
      if (!current) current = token;
      else if (current.length + 1 + token.length <= usable) current = `${current} ${token}`;
      else {
        lines.push(current);
        current = token;
      }
    }
    if (current) lines.push(current);
  }
  if (lines.length === 0) lines.push("");
  if (lines.length <= maxLines) return { lines, truncated: false };
  const clipped = lines.slice(0, Math.max(1, maxLines));
  clipped[clipped.length - 1] = truncatePlain(clipped[clipped.length - 1], usable);
  return { lines: clipped, truncated: true };
}

export function kanbanColumnsCount(innerWidth: number): number {
  if (innerWidth >= 86) return 4;
  if (innerWidth >= 44) return 2;
  return 1;
}

function statusDot(view: BoardView): string {
  return view.statusKind === "idle" ? "○" : "●";
}

function statusFg(view: BoardView): FgColor {
  if (view.statusKind === "error") return "error";
  if (view.statusKind === "ok") return "success";
  return "dim";
}

function renderColumn(
  view: BoardView,
  key: ColumnKey,
  width: number,
  theme: ThemeLike,
  cardCap: number,
): string[] {
  const meta = COLUMN_META.find((item) => item.key === key)!;
  const cards = view.cols[key];
  const lines: string[] = [];
  lines.push(
    lineFrom(
      [
        { text: `[${meta.label}]`, fg: "text" },
        { text: " ", fg: "text" },
        { text: String(cards.length), fg: "muted" },
      ],
      width,
      theme,
    ),
  );
  if (cards.length === 0) {
    lines.push(lineFrom([{ text: `${meta.glyph} empty`, fg: "dim" }], width, theme));
    return lines;
  }
  const shown = cards.slice(0, cardCap);
  for (const card of shown) {
    const titleLine: Seg[] = [
      { text: `${meta.glyph} `, fg: meta.fg },
      { text: card.id, fg: "text", bold: true },
      { text: " · ", fg: "muted" },
      { text: card.title, fg: "text" },
    ];
    lines.push(lineFrom(titleLine, width, theme));
    const owner = card.owner ? `@${card.owner}` : "unassigned";
    const seq = card.seq > 0 ? `#${card.seq}` : "—";
    const metaBits = [owner, seq];
    if (card.state) metaBits.push(card.state);
    lines.push(lineFrom([{ text: metaBits.join(" · "), fg: "dim" }], width, theme));
  }
  if (cards.length > shown.length) {
    lines.push(
      lineFrom(
        [{ text: `… +${cards.length - shown.length} more`, fg: "dim" }],
        width,
        theme,
      ),
    );
  }
  return lines;
}

export function renderKanbanBlock(
  view: BoardView,
  innerWidth: number,
  theme: ThemeLike,
  cardCap: number = MAX_CARDS_PER_COLUMN,
): string[] {
  const count = kanbanColumnsCount(innerWidth);
  const rows = Math.ceil(COLUMN_META.length / count);
  const gap = 2;
  const baseColWidth = Math.floor((innerWidth - gap * (count - 1)) / count);
  const remainder = innerWidth - (baseColWidth * count + gap * (count - 1));
  const output: string[] = [];
  for (let row = 0; row < rows; row += 1) {
    const group = COLUMN_META.slice(row * count, row * count + count);
    const rendered = group.map((meta, idx) => {
      const colWidth = idx === group.length - 1 ? baseColWidth + remainder : baseColWidth;
      return renderColumn(view, meta.key, colWidth, theme, cardCap);
    });
    const height = Math.max(...rendered.map((lines) => lines.length), 0);
    for (let lineIdx = 0; lineIdx < height; lineIdx += 1) {
      let line = "";
      group.forEach((_, idx) => {
        const colWidth = idx === group.length - 1 ? baseColWidth + remainder : baseColWidth;
        const piece = rendered[idx][lineIdx];
        if (piece !== undefined) {
          line += piece;
        } else {
          line += " ".repeat(colWidth);
        }
        if (idx < group.length - 1) line += " ".repeat(gap);
      });
      output.push(line);
    }
  }
  return output;
}

function renderRosterSummary(
  view: BoardView,
  innerWidth: number,
  theme: ThemeLike,
): string {
  const working = view.roster.filter((row) => row.state === "working").length;
  const blocked = view.roster.filter((row) => row.state === "blocked").length;
  const segs: Seg[] = [{ text: "Roster", fg: "text", bold: true }];
  if (view.roster.length === 0) {
    segs.push({ text: " · 0 members", fg: "muted" });
    return lineFrom(segs, innerWidth, theme);
  }
  segs.push({ text: ` · ${working} working · ${blocked} blocked · `, fg: "muted" });
  view.roster.forEach((row, idx) => {
    if (idx > 0) segs.push({ text: " · ", fg: "dim" });
    segs.push({ text: row.glyph, fg: ROSTER_FG[row.kind] });
    segs.push({ text: ` ${row.name}`, fg: "text" });
  });
  return lineFrom(segs, innerWidth, theme);
}

function renderRosterTable(
  view: BoardView,
  innerWidth: number,
  theme: ThemeLike,
): string[] {
  const compact = innerWidth < 52;
  const lines: string[] = [];
  if (compact) {
    const memberW = 12;
    const stateW = 8;
    const nowW = Math.max(8, innerWidth - memberW - stateW - 2);
    lines.push(
      lineFrom(
        [
          { text: "member".padEnd(memberW), fg: "dim" },
          { text: " ", fg: "dim" },
          { text: "state".padEnd(stateW), fg: "dim" },
          { text: " ", fg: "dim" },
          { text: truncatePlain("now", nowW), fg: "dim" },
        ],
        innerWidth,
        theme,
      ),
    );
    for (const row of view.roster) {
      lines.push(
        lineFrom(
          [
            { text: truncatePlain(`${row.glyph} ${row.name}`, memberW).padEnd(memberW), fg: "text" },
            { text: " ", fg: "text" },
            { text: truncatePlain(row.state, stateW).padEnd(stateW), fg: ROSTER_FG[row.kind] },
            { text: " ", fg: "text" },
            { text: row.now, fg: "muted" },
          ],
          innerWidth,
          theme,
        ),
      );
    }
    return lines;
  }
  const memberW = 14;
  const stateW = 8;
  const lastW = 6;
  const postsW = 5;
  const nowW = Math.max(8, innerWidth - memberW - stateW - lastW - postsW - 5);
  lines.push(
    lineFrom(
      [
        { text: "member".padEnd(memberW), fg: "dim" },
        { text: " ", fg: "dim" },
        { text: "state".padEnd(stateW), fg: "dim" },
        { text: " ", fg: "dim" },
        { text: "last".padEnd(lastW), fg: "dim" },
        { text: " ", fg: "dim" },
        { text: "posts".padEnd(postsW), fg: "dim" },
        { text: " ", fg: "dim" },
        { text: truncatePlain("now", nowW), fg: "dim" },
      ],
      innerWidth,
      theme,
    ),
  );
  for (const row of view.roster) {
    lines.push(
      lineFrom(
        [
          { text: truncatePlain(`${row.glyph} ${row.name}`, memberW).padEnd(memberW), fg: "text" },
          { text: " ", fg: "text" },
          { text: truncatePlain(row.state, stateW).padEnd(stateW), fg: ROSTER_FG[row.kind] },
          { text: " ", fg: "text" },
          { text: row.last.padEnd(lastW), fg: "muted" },
          { text: " ", fg: "text" },
          { text: String(row.posts).padEnd(postsW), fg: "muted" },
          { text: " ", fg: "text" },
          { text: truncatePlain(row.now, nowW), fg: "muted" },
        ],
        innerWidth,
        theme,
      ),
    );
  }
  return lines;
}

function postRouteWidth(innerWidth: number): number {
  if (innerWidth < 70) return Math.max(10, Math.floor(innerWidth * 0.32));
  return Math.max(14, Math.min(20, Math.floor(innerWidth * 0.2)));
}

function renderPostLine(
  entry: BoardEntry,
  innerWidth: number,
  selected: boolean,
  theme: ThemeLike,
): string {
  const showTime = innerWidth >= 76;
  const markerW = 1;
  const seqW = 4;
  const timeW = showTime ? 5 : 0;
  const routeW = postRouteWidth(innerWidth);
  const gaps = showTime ? 4 : 3;
  const textW = Math.max(4, innerWidth - markerW - seqW - timeW - routeW - gaps);
  const route = `${entry.agent} → ${postRoute(entry)}`;
  const segs: Seg[] = [
    { text: selected ? ">" : " ", fg: selected ? "accent" : "dim" },
    { text: " ", fg: "muted" },
    { text: `#${entry.seq}`.padEnd(seqW), fg: selected ? "text" : "dim" },
    { text: " ", fg: "muted" },
  ];
  if (showTime) {
    segs.push({ text: formatPostTime(entry.ts).padEnd(timeW), fg: "dim" });
    segs.push({ text: " ", fg: "muted" });
  }
  segs.push({ text: truncatePlain(route, routeW).padEnd(routeW), fg: selected ? "text" : "muted" });
  segs.push({ text: " ", fg: "muted" });
  segs.push({ text: entry.text, fg: "text", bold: selected });
  return lineFrom(segs, innerWidth, theme);
}

function normalizeLine(line: string, innerWidth: number, theme: ThemeLike): string {
  const plain = line.replace(/\x1b\[[0-9;]*m/g, "");
  const missing = innerWidth - plain.length;
  if (missing <= 0) return line;
  return `${line}${" ".repeat(missing)}`;
}

function workText(view: BoardView): string {
  const blocked = Object.keys(view.blockedAgents).length;
  const doing = view.doingCount;
  if (view.entries.length === 0 && view.agents.length === 0) return "waiting for posts";
  if (blocked > 0) {
    const parts = [`${blocked} blocked`];
    if (doing > 0) parts.unshift(`${doing} working`);
    return `${parts.join(" · ")} · follow scrolls on new posts`;
  }
  if (view.totalUnits > 0 && view.doneUnits === view.totalUnits) return "all done";
  if (doing > 0) return `${doing} working · follow scrolls on new posts`;
  return "idle";
}

function renderWorkLine(view: BoardView, innerWidth: number, theme: ThemeLike): string {
  const text = workText(view);
  const room = innerWidth - text.length - 4;
  const leftLen = Math.max(0, Math.floor(room / 2));
  const rightLen = Math.max(0, room - leftLen);
  const line =
    theme.fg("borderMuted", "─".repeat(leftLen)) +
    " " +
    theme.fg("warning", "◐") +
    " " +
    text +
    " " +
    theme.fg("borderMuted", "─".repeat(rightLen));
  return normalizeLine(line, innerWidth, theme);
}

function renderKeybar(innerWidth: number, theme: ThemeLike): string {
  const keys = [
    "↑↓ select",
    "enter message",
    "f follow",
    "p filter",
    "o roster",
    "r reload",
    "q close",
  ];
  while (keys.length > 1 && keys.join(" · ").length > innerWidth) keys.shift();
  return lineFrom([{ text: keys.join(" · "), fg: "muted" }], innerWidth, theme);
}

function renderMeter(view: BoardView, innerWidth: number, theme: ThemeLike): string {
  const pct = view.totalUnits > 0 ? Math.round((view.doneUnits / view.totalUnits) * 100) : 0;
  const filled = view.totalUnits > 0 ? Math.round((view.doneUnits / view.totalUnits) * 8) : 0;
  const segs: Seg[] = [
    { text: "◐ ", fg: "warning" },
    { text: `head ${view.head}`, fg: "text" },
    { text: " · ", fg: "dim" },
    { text: `${view.entries.length} msg`, fg: "muted" },
    { text: " · ", fg: "dim" },
    { text: `${view.agents.length} agents`, fg: "muted" },
    { text: " · ", fg: "dim" },
    { text: "■".repeat(filled), fg: "accent" },
    { text: "□".repeat(8 - filled), fg: "dim" },
    { text: ` ${view.doneUnits}/${view.totalUnits}`, fg: "text" },
    { text: ` · ${pct}%`, fg: "muted" },
  ];
  return lineFrom(segs, innerWidth, theme);
}

function renderStatus(view: BoardView, innerWidth: number, theme: ThemeLike): string {
  let statusMsg = `head ${view.head} · ${view.entries.length} messages`;
  if (view.agents.length > 0 && view.totalUnits > 0 && view.doneUnits === view.totalUnits) {
    statusMsg = `all ${view.totalUnits} done · head ${view.head}`;
  }
  const left: Seg[] = [
    { text: `${statusDot(view)} `, fg: statusFg(view) },
    { text: `team-board · ${statusMsg}`, fg: "text" },
  ];
  const pct = view.totalUnits > 0 ? Math.round((view.doneUnits / view.totalUnits) * 100) : 0;
  const right: Seg[] = [
    { text: `${view.doneUnits}/${view.totalUnits} done · ${pct}% · pi-console`, fg: "muted" },
  ];
  return sidesLine(left, right, innerWidth, theme);
}

export interface MessageDetail {
  header: string;
  lines: string[];
  truncated: boolean;
}

export function selectedEntry(view: BoardView, selectedSeq: number): BoardEntry | null {
  if (view.entries.length === 0) return null;
  return (
    view.entries.find((entry) => entry.seq === selectedSeq) ??
    view.lastEntry ??
    view.entries[view.entries.length - 1]
  );
}

export function messageDetail(
  entry: BoardEntry | null,
  innerWidth: number,
  maxLines: number,
): MessageDetail | null {
  if (!entry) return null;
  const route = postRoute(entry);
  const linesInText = Math.max(1, entry.text.split(/\r?\n/).length);
  const header = truncatePlain(
    `Message · #${entry.seq} ${entry.agent} → ${route} · ${formatPostTime(entry.ts)} · lines 1–${linesInText} of ${linesInText}`,
    innerWidth,
  );
  const wrapped = wrapText(entry.text, Math.max(8, innerWidth - 2), maxLines);
  return {
    header,
    lines: wrapped.lines.map((line) => `  ${line}`),
    truncated: wrapped.truncated,
  };
}

export function renderBoardLines(
  view: BoardView,
  ui: BoardUiState,
  width: number,
  height: number | undefined,
  theme: ThemeLike,
): string[] {
  const totalWidth = Math.max(24, Math.floor(width));
  const innerWidth = Math.max(12, totalWidth - 4);
  const availBody = height && height > 0 ? Math.max(8, Math.floor(height) - 2) : undefined;
  const filter = FILTERS[ui.filterIdx % FILTERS.length];
  const filtered = visibleEntries(view.entries, ui.filterIdx);
  const colCount = kanbanColumnsCount(innerWidth);
  const rostersShown = ui.showRoster;
  const messageLinesMax = availBody && availBody < 28 ? 1 : 2;
  const selected = selectedEntry(view, ui.selectedSeq);
  const detail = ui.showMessage ? messageDetail(selected, innerWidth, messageLinesMax) : null;
  const rosterExtra = rostersShown ? view.roster.length + 1 : 0;
  const messageExtra = detail ? 1 + detail.lines.length : 0;
  const tryLayout = (cardCap: number, postCap: number): string[] => {
    const kanban = renderKanbanBlock(view, innerWidth, theme, cardCap);
    const kanbanTitle = lineFrom(
      [
        { text: "Kanban", fg: "text", bold: true },
        {
          text: ` · ${view.totalUnits} ${view.unitLabel}${view.needsCount > 0 ? ` · ${view.needsCount} needs you` : ""}`,
          fg: "muted",
        },
      ],
      innerWidth,
      theme,
    );
    const lines: string[] = [];
    const dot = statusDot(view);
    const headerLeft: Seg[] = [
      { text: `${dot} `, fg: statusFg(view) },
      { text: `Board ${view.slug}`, fg: "text", bold: true },
      {
        text: ` · ${view.entries.length} posts · ${view.lastTs ? formatAge(view.lastTs) : "—"} · [follow: ${ui.follow ? "on" : "off"}]`,
        fg: "muted",
      },
    ];
    let headerRightText = `pi-console · ${colCount} cols · ${view.doneUnits}/${view.totalUnits} done`;
    if (innerWidth < 64) headerRightText = `${view.doneUnits}/${view.totalUnits} done`;
    const headerRight: Seg[] = [{ text: headerRightText, fg: "dim" }];
    lines.push(sidesLine(headerLeft, headerRight, innerWidth, theme));
    lines.push(kanbanTitle);
    lines.push(...kanban);
    lines.push(renderRosterSummary(view, innerWidth, theme));
    if (rostersShown) lines.push(...renderRosterTable(view, innerWidth, theme));
    lines.push(
      lineFrom(
        [
          { text: "Posts", fg: "text", bold: true },
          { text: ` · ${view.entries.length} · from: anyone · to: ${filter.label}`, fg: "muted" },
        ],
        innerWidth,
        theme,
      ),
    );
    const shownEntries = postCap > 0 ? filtered.slice(-postCap) : [];
    const hiddenFiltered = filtered.length - shownEntries.length;
    if (hiddenFiltered > 0) {
      lines.push(
        lineFrom([{ text: `… ${hiddenFiltered} earlier posts`, fg: "dim" }], innerWidth, theme),
      );
    }
    if (view.entries.length === 0) {
      lines.push(
        lineFrom([{ text: "No board messages yet.", fg: "dim" }], innerWidth, theme),
      );
    } else if (filtered.length === 0) {
      lines.push(
        lineFrom([{ text: `No posts match filter: ${filter.label}`, fg: "dim" }], innerWidth, theme),
      );
    } else if (shownEntries.length === 0) {
      lines.push(
        lineFrom([{ text: "… no posts fit in this height (resize terminal)", fg: "dim" }], innerWidth, theme),
      );
    }
    for (const entry of shownEntries) {
      lines.push(renderPostLine(entry, innerWidth, entry.seq === selected?.seq, theme));
    }
    if (detail) {
      lines.push(lineFrom([{ text: detail.header, fg: "text" }], innerWidth, theme));
      for (const line of detail.lines) {
        lines.push(lineFrom([{ text: line, fg: "text" }], innerWidth, theme));
      }
    }
    lines.push(renderWorkLine(view, innerWidth, theme));
    lines.push(renderKeybar(innerWidth, theme));
    lines.push(renderMeter(view, innerWidth, theme));
    lines.push(renderStatus(view, innerWidth, theme));
    return lines;
  };

  let body: string[] | null = null;
  if (!availBody) {
    body = tryLayout(MAX_CARDS_PER_COLUMN, POST_LIMIT);
  } else {
    fit: for (const cardCap of [MAX_CARDS_PER_COLUMN, 3, 2, 1]) {
      for (let postCap = POST_LIMIT; postCap >= 0; postCap -= 1) {
        const attempt = tryLayout(cardCap, postCap);
        if (attempt.length <= availBody) {
          body = attempt;
          break fit;
        }
      }
    }
  }
  if (!body) {
    body = tryLayout(1, 0);
  }
  if (availBody && body.length > availBody) {
    body = [
      ...body.slice(0, availBody - 1),
      lineFrom([{ text: "…", fg: "dim" }], innerWidth, theme),
    ];
  }
  const border = (text: string) => theme.fg("border", text);
  const top = border(`┌${"─".repeat(Math.max(0, totalWidth - 2))}┐`);
  const bottom = border(`└${"─".repeat(Math.max(0, totalWidth - 2))}┘`);
  const framed = body.map((line) => {
    const padded = normalizeLine(line, innerWidth, theme);
    return `${border("│")} ${padded} ${border("│")}`;
  });
  return [top, ...framed, bottom];
}

export function renderWidgetLines(
  view: BoardView | null,
  width: number,
  theme: ThemeLike,
): string[] {
  if (!view) return [];
  const totalWidth = Math.max(20, Math.floor(width));
  const pct = view.totalUnits > 0 ? Math.round((view.doneUnits / view.totalUnits) * 100) : 0;
  const blocked = Object.keys(view.blockedAgents).length;
  const left: Seg[] = [
    { text: `${statusDot(view)} `, fg: statusFg(view) },
    { text: `board ${view.slug}`, fg: "text", bold: true },
    {
      text: ` · ${view.doneUnits}/${view.totalUnits} done · ${blocked} blocked · ${view.entries.length} posts · ${view.lastTs ? formatAge(view.lastTs) : "—"}`,
      fg: "muted",
    },
  ];
  const right: Seg[] = [{ text: "/board", fg: "dim" }];
  const line1 = sidesLine(left, right, totalWidth, theme);
  const segs: Seg[] = [];
  let first = true;
  for (const meta of COLUMN_META) {
    const cards = view.cols[meta.key];
    if (!first) segs.push({ text: " · ", fg: "dim" });
    first = false;
    segs.push({ text: meta.glyph, fg: meta.fg });
    segs.push({ text: ` ${meta.label} ${cards.length}`, fg: "text" });
    const ids = cards.slice(0, 4).map((card) => card.id);
    if (ids.length > 0) segs.push({ text: ` ${ids.join(" ")}`, fg: "muted" });
    if (cards.length > ids.length) segs.push({ text: ` +${cards.length - ids.length}`, fg: "dim" });
  }
  const line2 = lineFrom(segs, totalWidth, theme);
  return [line1, line2];
}

export function formatBoardText(view: BoardView, limit: number = 6): string {
  const lines: string[] = [];
  const pct = view.totalUnits > 0 ? Math.round((view.doneUnits / view.totalUnits) * 100) : 0;
  lines.push(
    `${statusDot(view)} Board ${view.slug} · ${view.doneUnits}/${view.totalUnits} done (${pct}%) · ${view.entries.length} posts · ${view.agents.length} agents`,
  );
  lines.push(
    `Kanban · ${view.totalUnits} ${view.unitLabel}${view.needsCount > 0 ? ` · ${view.needsCount} needs you` : ""}`,
  );
  for (const meta of COLUMN_META) {
    const cards = view.cols[meta.key];
    if (cards.length === 0) {
      lines.push(`  [${meta.label}] 0 · ${meta.glyph} empty`);
      continue;
    }
    lines.push(`  [${meta.label}] ${cards.length}`);
    for (const card of cards) {
      const owner = card.owner ? `@${card.owner}` : "unassigned";
      const seq = card.seq > 0 ? `#${card.seq}` : "—";
      lines.push(`    ${meta.glyph} ${card.id} · ${card.title} · ${owner} · ${seq}${card.state ? ` · ${card.state}` : ""}`);
    }
  }
  if (view.roster.length > 0) {
    lines.push(
      `Roster · ${view.roster.map((row) => `${row.glyph} ${row.name} ${row.state}`).join(" · ")}`,
    );
  }
  lines.push(`Posts · ${view.entries.length}`);
  if (view.entries.length === 0) {
    lines.push("  No board messages yet.");
  } else {
    const recent = view.entries.slice(-limit);
    const hidden = view.entries.length - recent.length;
    if (hidden > 0) lines.push(`  … ${hidden} earlier posts`);
    for (const entry of recent) {
      lines.push(
        `  #${entry.seq} ${formatPostTime(entry.ts)} ${entry.agent} → ${postRoute(entry)}  ${entry.text}`,
      );
    }
    const last = view.lastEntry;
    if (last) {
      lines.push(`Message · #${last.seq} ${last.agent} → ${postRoute(last)}`);
      for (const line of last.text.split(/\r?\n/)) lines.push(`  ${line}`);
    }
  }
  if (view.statusKind === "error") lines.push("Status: blocked");
  else if (view.statusKind === "ok") lines.push("Status: active");
  else lines.push("Status: idle");
  return lines.join("\n");
}
