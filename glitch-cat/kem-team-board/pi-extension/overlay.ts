import type { BoardUiState, ThemeLike } from "./render.ts";
import { renderBoardLines } from "./render.ts";
import {
  FILTERS,
  buildBoardView,
  runSignature,
  visibleEntries,
  type BoardView,
} from "./state.ts";

export interface TuiLike {
  requestRender(force?: boolean): void;
  terminal?: { rows?: number };
}

export interface KeybindingsLike {
  matches?(data: string, action: string): boolean;
}

export interface BoardOverlayOptions {
  root: string;
  slug: string;
  tui: TuiLike;
  theme: ThemeLike;
  keybindings?: KeybindingsLike;
  done: (result?: void) => void;
  intervalMs?: number;
}

const UP_KEYS = new Set(["\x1b[A", "\x1bOA", "k"]);
const DOWN_KEYS = new Set(["\x1b[B", "\x1bOB", "j"]);
const ENTER_KEYS = new Set(["\r", "\n"]);
const ESC_KEYS = new Set(["\x1b"]);

export class BoardOverlay {
  readonly root: string;
  readonly slug: string;
  readonly ui: BoardUiState;
  private view: BoardView;
  private sig: string;
  private readonly tui: TuiLike;
  private readonly theme: ThemeLike;
  private readonly keybindings?: KeybindingsLike;
  private readonly done: (result?: void) => void;
  private readonly intervalMs: number;
  private timer: ReturnType<typeof setInterval> | null = null;
  private closed = false;

  constructor(options: BoardOverlayOptions) {
    this.root = options.root;
    this.slug = options.slug;
    this.tui = options.tui;
    this.theme = options.theme;
    this.keybindings = options.keybindings;
    this.done = options.done;
    this.intervalMs = Math.max(100, options.intervalMs ?? 1000);
    this.view = buildBoardView(this.root, this.slug);
    this.sig = runSignature(this.root, this.slug);
    this.ui = {
      filterIdx: 0,
      follow: true,
      selectedSeq: this.view.lastEntry?.seq ?? 0,
      showMessage: true,
      showRoster: false,
    };
    this.timer = setInterval(() => this.tick(), this.intervalMs);
  }

  get currentView(): BoardView {
    return this.view;
  }

  private latestVisibleSeq(): number {
    const visible = visibleEntries(this.view.entries, this.ui.filterIdx);
    return visible.length > 0 ? visible[visible.length - 1].seq : this.view.lastEntry?.seq ?? 0;
  }

  private refresh(force: boolean): boolean {
    const nextSig = runSignature(this.root, this.slug);
    if (!force && nextSig === this.sig) return false;
    const previousLatest = this.view.lastEntry?.seq ?? 0;
    const nextView = buildBoardView(this.root, this.slug);
    this.view = nextView;
    this.sig = nextSig;
    const latest = nextView.lastEntry?.seq ?? 0;
    const visible = visibleEntries(nextView.entries, this.ui.filterIdx);
    const selectedVisible = visible.some((entry) => entry.seq === this.ui.selectedSeq);
    if (this.ui.follow && latest !== previousLatest && latest > 0) {
      this.ui.selectedSeq = this.latestVisibleSeq();
    } else if (!selectedVisible) {
      this.ui.selectedSeq = this.latestVisibleSeq();
    }
    return true;
  }

  private tick(): void {
    if (this.closed) return;
    try {
      this.refresh(false);
    } catch {}
    this.tui.requestRender();
  }

  private move(delta: number): void {
    const visible = visibleEntries(this.view.entries, this.ui.filterIdx);
    if (visible.length === 0) return;
    const currentIdx = visible.findIndex((entry) => entry.seq === this.ui.selectedSeq);
    const startIdx = currentIdx < 0 ? visible.length - 1 : currentIdx;
    const nextIdx = Math.max(0, Math.min(visible.length - 1, startIdx + delta));
    this.ui.selectedSeq = visible[nextIdx].seq;
    this.ui.follow = false;
  }

  private cycleFilter(): void {
    this.ui.filterIdx = (this.ui.filterIdx + 1) % FILTERS.length;
    const visible = visibleEntries(this.view.entries, this.ui.filterIdx);
    if (!visible.some((entry) => entry.seq === this.ui.selectedSeq)) {
      this.ui.selectedSeq = this.latestVisibleSeq();
    }
  }

  private toggleFollow(): void {
    this.ui.follow = !this.ui.follow;
    if (this.ui.follow) this.ui.selectedSeq = this.latestVisibleSeq();
  }

  private close(): void {
    if (this.closed) return;
    this.closed = true;
    this.dispose();
    this.done();
  }

  handleInput(data: string): void {
    if (this.closed) return;
    if (UP_KEYS.has(data)) {
      this.move(-1);
      this.tui.requestRender();
      return;
    }
    if (DOWN_KEYS.has(data)) {
      this.move(1);
      this.tui.requestRender();
      return;
    }
    if (ENTER_KEYS.has(data)) {
      this.ui.showMessage = !this.ui.showMessage;
      this.tui.requestRender();
      return;
    }
    if (data === "f") {
      this.toggleFollow();
      this.tui.requestRender();
      return;
    }
    if (data === "p") {
      this.cycleFilter();
      this.tui.requestRender();
      return;
    }
    if (data === "o") {
      this.ui.showRoster = !this.ui.showRoster;
      this.tui.requestRender();
      return;
    }
    if (data === "r") {
      this.refresh(true);
      this.tui.requestRender();
      return;
    }
    if (data === "q" || ESC_KEYS.has(data)) {
      this.close();
      return;
    }
    if (this.keybindings?.matches?.(data, "tui.select.cancel")) {
      this.close();
    }
  }

  render(width: number): string[] {
    const rows = this.tui.terminal?.rows ?? process.stdout.rows ?? 40;
    const height = Math.max(10, Math.floor(rows * 0.9));
    return renderBoardLines(this.view, this.ui, width, height, this.theme);
  }

  invalidate(): void {}

  dispose(): void {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}
