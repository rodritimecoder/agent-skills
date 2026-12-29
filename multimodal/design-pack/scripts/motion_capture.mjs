#!/usr/bin/env node

import fs from "fs";
import path from "path";
import { launchChromium } from "./browser_launch.mjs";

const BOOL_FLAGS = { "--json": "json" };
const VALUE_FLAGS = {
  "--url": ["url", String],
  "--out": ["out", String],
  "--fps": ["fps", Number],
  "--frames": ["frames", Number],
  "--width": ["width", Number],
  "--height": ["height", Number],
  "--selector": ["selector", String],
  "--loop-end-sec": ["loopEndSec", Number],
  "--determinism-frame": ["determinismFrame", Number],
};

function fail(msg) {
  console.error(`motion_capture: ${msg}`);
  process.exit(2);
}

function usage() {
  console.log([
    "Usage: motion_capture.mjs --url <url> --out <dir> [options]",
    "  --url <url>              Target URL exposing window.film.frame(t) or window.seek(t)",
    "  --out <dir>              Output directory for f_00001.png ...",
    "  --fps <n>                Framerate in Hz (default 30)",
    "  --frames <n>             Number of frames to capture (default 1)",
    "  --width <px>             Stage width in px (default 420)",
    "  --height <px>            Stage height in px (default 420)",
    "  --selector <css>         Stage CSS selector (default #stage)",
    "  --loop-end-sec <sec>     Optional timestamp for f_loop_end.png",
    "  --determinism-frame <n>  Optional 1-based frame index re-captured as f_det_probe.png",
    "  --json                   Emit JSON report to stdout",
    "  -h, --help               Show help and exit",
    "Exit codes: 0 ok, 1 runtime failure, 2 usage error, 3 playwright/chrome unavailable.",
  ].join("\n"));
}

function parseArgs(argv) {
  const opts = {
    url: "",
    out: "",
    fps: 30,
    frames: 1,
    width: 420,
    height: 420,
    selector: "#stage",
    loopEndSec: null,
    determinismFrame: null,
    json: false,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "-h" || a === "--help") {
      usage();
      process.exit(0);
    } else if (Object.hasOwn(BOOL_FLAGS, a)) {
      opts[BOOL_FLAGS[a]] = true;
    } else if (Object.hasOwn(VALUE_FLAGS, a) && i + 1 < argv.length) {
      const [key, parse] = VALUE_FLAGS[a];
      opts[key] = parse(argv[++i]);
    } else {
      fail(`unknown or incomplete option: ${a}`);
    }
  }
  if (!opts.url || !opts.out) fail("--url and --out are required");
  if (!Number.isFinite(opts.fps) || opts.fps <= 0) fail("--fps must be > 0");
  if (!Number.isInteger(opts.frames) || opts.frames < 1) fail("--frames must be an integer >= 1");
  if (opts.determinismFrame !== null && (!Number.isInteger(opts.determinismFrame) || opts.determinismFrame < 1 || opts.determinismFrame > opts.frames)) {
    fail("--determinism-frame must be an integer in 1..frames");
  }
  if (!Number.isFinite(opts.width) || opts.width <= 0 || !Number.isFinite(opts.height) || opts.height <= 0) {
    fail("--width and --height must be > 0");
  }
  if (opts.loopEndSec !== null && !Number.isFinite(opts.loopEndSec)) fail("--loop-end-sec must be numeric");
  return opts;
}

function stepFrame(page, tSec) {
  return page.evaluate(async (t) => {
    if (window.film && typeof window.film.frame === "function") await window.film.frame(t);
    else await window.seek(t);
    await new Promise((r) => requestAnimationFrame(() => r()));
  }, tSec);
}

(async () => {
  const opts = parseArgs(process.argv);
  fs.mkdirSync(opts.out, { recursive: true });

  const isRoot = ["html", "body", ":root", "page"].includes(opts.selector.toLowerCase());
  const viewport = isRoot
    ? { width: Math.round(opts.width), height: Math.round(opts.height) }
    : { width: Math.max(Math.round(opts.width) + 96, 640), height: Math.max(Math.round(opts.height) + 200, 640) };

  const browser = await launchChromium("motion_capture", {
    args: ["--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--hide-scrollbars"],
  });
  const pageErrors = [];
  const consoleErrors = [];
  let loopEndCaptured = false;
  let detProbeCaptured = false;
  let fatalMessage = null;

  try {
    const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on("pageerror", (err) => pageErrors.push(String(err)));
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto(opts.url, { waitUntil: "load" });
    await page.evaluate(async () => {
      if (window.film && window.film.ready) await window.film.ready;
      await new Promise((r) => requestAnimationFrame(() => r()));
    });

    const hasDriver = await page.evaluate(
      () => (window.film && typeof window.film.frame === "function") || typeof window.seek === "function"
    );
    if (!hasDriver) {
      const errs = [...pageErrors, ...consoleErrors];
      fatalMessage = `motion_capture: page does not expose window.film.frame(t) or window.seek(t)${errs.length ? ` (${errs.join("; ")})` : ""}`;
    }

    let target = page;
    if (!fatalMessage && !isRoot) {
      const loc = page.locator(opts.selector).first();
      if ((await loc.count()) === 0) fatalMessage = `motion_capture: selector not found: ${opts.selector}`;
      else target = loc;
    }

    if (!fatalMessage) {
      for (let i = 0; i < opts.frames; i++) {
        await stepFrame(page, i / opts.fps);
        await target.screenshot({ path: path.join(opts.out, `f_${String(i + 1).padStart(5, "0")}.png`) });
      }
      if (opts.loopEndSec !== null) {
        await stepFrame(page, opts.loopEndSec);
        await target.screenshot({ path: path.join(opts.out, "f_loop_end.png") });
        loopEndCaptured = true;
      }
      if (opts.determinismFrame !== null) {
        if (opts.frames === 1 && opts.loopEndSec === null) await stepFrame(page, 1 / opts.fps);
        const probeSec = (opts.determinismFrame - 1) / opts.fps;
        await stepFrame(page, probeSec);
        await target.screenshot({ path: path.join(opts.out, "f_det_probe.png") });
        fs.writeFileSync(
          path.join(opts.out, "f_det_probe.json"),
          JSON.stringify({ frame: opts.determinismFrame, t_sec: probeSec }, null, 2) + "\n",
          "utf-8"
        );
        detProbeCaptured = true;
      }
    }
    await context.close();
  } finally {
    await browser.close();
  }

  if (fatalMessage) {
    console.error(fatalMessage);
    process.exit(1);
  }

  const ok = pageErrors.length === 0 && consoleErrors.length === 0;
  const report = {
    ok,
    frames: opts.frames,
    fps: opts.fps,
    width: opts.width,
    height: opts.height,
    selector: opts.selector,
    out: path.resolve(opts.out),
    loop_end_captured: loopEndCaptured,
    determinism_probe_frame: opts.determinismFrame,
    determinism_probe_captured: detProbeCaptured,
    page_errors: pageErrors,
    console_errors: consoleErrors,
  };
  if (opts.json) console.log(JSON.stringify(report, null, 2));
  else {
    console.log(`captured ${opts.frames} frame(s) at ${opts.fps} fps -> ${opts.out}`);
    if (!ok) {
      for (const e of pageErrors) console.error(`pageerror: ${e}`);
      for (const e of consoleErrors) console.error(`console.error: ${e}`);
    }
  }
  process.exit(ok ? 0 : 1);
})();
