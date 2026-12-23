import { existsSync } from "node:fs";

import type { ExtensionAPI, ExtensionCommandContext } from "@earendil-works/pi-coding-agent";

import { BoardOverlay } from "./overlay.ts";
import { formatBoardText, type ThemeLike } from "./render.ts";
import { buildBoardView, resolveSlug } from "./state.ts";
import { BoardWidget } from "./widget.ts";

export function rootDir(cwd: string): string {
  const envRoot = process.env.ORCHID_PI_ROOT?.trim();
  if (envRoot && existsSync(envRoot)) return envRoot;
  return cwd;
}

function report(ctx: ExtensionCommandContext, message: string, type: "info" | "warning" | "error"): void {
  if (ctx.hasUI && typeof ctx.ui?.notify === "function") {
    ctx.ui.notify(message, type);
    return;
  }
  process.stdout.write(`${message}\n`);
}

export default function kemTeamBoard(pi: ExtensionAPI): void {
  let widget: BoardWidget | null = null;

  pi.on("session_start", async (_event, ctx) => {
    try {
      if (!ctx.hasUI || typeof ctx.ui?.setWidget !== "function") return;
      const root = () => rootDir(ctx.cwd);
      ctx.ui.setWidget(
        "board",
        (tui, theme) => {
          widget = new BoardWidget({
            root,
            theme: theme as unknown as ThemeLike,
            tui,
          });
          return widget;
        },
        { placement: "aboveEditor" },
      );
    } catch {}
  });

  pi.on("session_shutdown", async (_event, ctx) => {
    try {
      if (widget) {
        widget.dispose();
        widget = null;
      }
      if (ctx.hasUI && typeof ctx.ui?.setWidget === "function") {
        ctx.ui.setWidget("board", undefined);
      }
    } catch {}
  });

  pi.registerCommand("board", {
    description: "Open the live APIV team board overlay (/board [slug])",
    handler: async (args, ctx) => {
      const root = rootDir(ctx.cwd);
      const slug = resolveSlug(root, args);
      if (!slug) {
        report(
          ctx,
          "board: no APIV plan found (.apiv/active missing; run /apiv use <slug> or /board <slug>)",
          "error",
        );
        return;
      }
      const view = buildBoardView(root, slug);
      if (ctx.mode === "tui" && typeof ctx.ui?.custom === "function") {
        await ctx.ui.custom(
          (tui, theme, keybindings, done) =>
            new BoardOverlay({
              root,
              slug,
              tui,
              theme: theme as unknown as ThemeLike,
              keybindings,
              done,
            }),
          {
            overlay: true,
            overlayOptions: {
              anchor: "center",
              width: "94%",
              maxHeight: "92%",
              margin: 1,
            },
          },
        );
        return;
      }
      report(ctx, formatBoardText(view), "info");
    },
  });
}
