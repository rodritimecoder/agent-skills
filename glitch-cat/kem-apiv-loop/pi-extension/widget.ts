import type { ThemeLike } from "./render.ts";
import { renderWidgetLines } from "./render.ts";
import {
  buildBoardView,
  resolveWidgetSlug,
  runSignature,
  type BoardView,
} from "./state.ts";

export interface TuiLike {
  requestRender(force?: boolean): void;
}

export interface BoardWidgetOptions {
  root: () => string;
  theme: ThemeLike;
  tui: TuiLike;
  intervalMs?: number;
}

export class BoardWidget {
  private readonly getRoot: () => string;
  private readonly theme: ThemeLike;
  private readonly tui: TuiLike;
  private readonly intervalMs: number;
  private timer: ReturnType<typeof setInterval> | null = null;
  private slug: string | null = null;
  private sig = "";
  private view: BoardView | null = null;

  constructor(options: BoardWidgetOptions) {
    this.getRoot = options.root;
    this.theme = options.theme;
    this.tui = options.tui;
    this.intervalMs = Math.max(100, options.intervalMs ?? 1000);
    this.refresh();
    this.timer = setInterval(() => {
      try {
        this.refresh();
      } catch {}
      this.tui.requestRender();
    }, this.intervalMs);
  }

  private refresh(): void {
    const root = this.getRoot();
    const slug = resolveWidgetSlug(root);
    if (!slug) {
      this.slug = null;
      this.sig = "";
      this.view = null;
      return;
    }
    const sig = runSignature(root, slug);
    if (slug === this.slug && sig === this.sig && this.view) return;
    this.slug = slug;
    this.sig = sig;
    this.view = buildBoardView(root, slug);
  }

  render(width: number): string[] {
    return renderWidgetLines(this.view, width, this.theme);
  }

  invalidate(): void {}

  dispose(): void {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}
