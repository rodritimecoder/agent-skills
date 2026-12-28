#!/usr/bin/env node

import fs from "fs";
import path from "path";
import { launchChromium } from "./browser_launch.mjs";

const VALID_INSPECT_VIEWS = ["default", "front", "right", "top", "iso"];
const VALID_INSPECT_MODES = ["shaded", "normals", "wire"];
const BOOL_FLAGS = { "--json": "json", "--inspect": "inspect", "--scroll": "scroll" };
const csv = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
const str = (v) => v;
const VALUE_FLAGS = {
  "--url": ["url", str],
  "--out": ["out", str],
  "--fps": ["fps", Number],
  "--frames": ["frames", Number],
  "--width": ["width", Number],
  "--height": ["height", Number],
  "--selector": ["selector", str],
  "--loop-end-sec": ["loopEndSec", Number],
  "--determinism-frame": ["determinismFrame", Number],
  "--params": ["paramsPath", str],
  "--views": ["views", csv],
  "--modes": ["modes", csv],
  "--mode": ["modes", csv],
  "--t": ["tSec", Number],
  "--scroll-max-px": ["scrollMaxPx", Number],
};

function fail(msg) {
  console.error(`motion_capture: ${msg}`);
  process.exit(2);
}

function usage() {
  console.log([
    "Usage: motion_capture.mjs --url <url> --out <dir> [options]",
    "  --url <url>            Target URL to open (exposing window.film.frame(t) or window.seek(t))",
    "  --out <dir>            Output directory for f_00001.png ...",
    "  --fps <n>              Framerate in Hz (default 30)",
    "  --frames <n>           Number of frames to capture (default 1)",
    "  --width <px>           Target stage width in px (default 420)",
    "  --height <px>          Target stage height in px (default 420)",
    "  --selector <css>       Stage CSS selector (default #stage)",
    "  --loop-end-sec <sec>   Optional timestamp to capture f_loop_end.png",
    "  --determinism-frame <n>  Optional 1-based frame index to re-capture out of order as f_det_probe.png",
    "  --params <path>        Optional JSON parameter overrides applied via window.film.setParams()",
    "  --inspect              Capture multi-view/mode diagnostic PNGs and mesh stats at --t",
    "  --views <csv>          Views for --inspect (default front,right,top,iso)",
    "  --modes <csv>          Modes for --inspect (default shaded; shaded,normals,wire)",
    "  --t <sec>              Timestamp in seconds for --inspect (default 0.0)",
    "  --scroll               Capture via browser scrolling instead of window.film.frame(t)",
    "  --scroll-max-px <px>   Optional max scroll distance in px (default: scrollHeight - innerHeight)",
    "  --json                 Emit structured JSON report to stdout",
    "  -h, --help             Show this help and exit",
    "Exit codes: 0 ok, 1 runtime failure, 2 usage error, 3 playwright unavailable.",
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
    paramsPath: null,
    paramsObj: null,
    inspect: false,
    views: ["front", "right", "top", "iso"],
    modes: ["shaded"],
    tSec: 0.0,
    scroll: false,
    scrollMaxPx: null,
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
  if (opts.scrollMaxPx !== null && (!Number.isFinite(opts.scrollMaxPx) || opts.scrollMaxPx < 0)) {
    fail("--scroll-max-px must be >= 0");
  }
  if (!Number.isFinite(opts.tSec)) fail("--t must be numeric");
  if (!opts.views.length || opts.views.some((v) => !VALID_INSPECT_VIEWS.includes(v))) {
    fail(`--views entries must be in ${VALID_INSPECT_VIEWS.join(",")}`);
  }
  if (!opts.modes.length || opts.modes.some((m) => !VALID_INSPECT_MODES.includes(m))) {
    fail(`--modes entries must be in ${VALID_INSPECT_MODES.join(",")}`);
  }
  if (opts.paramsPath !== null) {
    let rawParams = "";
    try {
      rawParams = fs.readFileSync(opts.paramsPath, "utf-8");
    } catch (err) {
      fail(`cannot read --params file ${opts.paramsPath}: ${err.message}`);
    }
    let parsed = null;
    try {
      parsed = JSON.parse(rawParams);
    } catch (err) {
      fail(`invalid JSON in --params file ${opts.paramsPath}: ${err.message}`);
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      fail(`--params JSON must be an object: ${opts.paramsPath}`);
    }
    opts.paramsObj = parsed;
  }
  return opts;
}

function stepFrame(page, tSec) {
  return page.evaluate(async (t) => {
    if (window.film && typeof window.film.frame === "function") await window.film.frame(t);
    else await window.seek(t);
    await new Promise((r) => requestAnimationFrame(() => r()));
  }, tSec);
}

function scrollToState(page, scrollY, progress) {
  return page.evaluate(async ({ y, p }) => {
    window.scrollTo({ top: y, left: 0, behavior: "instant" });
    window.dispatchEvent(new Event("scroll"));
    if (typeof window.onScrollProgress === "function") await window.onScrollProgress(p, y);
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  }, { y: scrollY, p: progress });
}

async function captureAt(page, target, outPath, tSec) {
  await stepFrame(page, tSec);
  await target.screenshot({ path: outPath });
}

async function captureAtScroll(page, target, outPath, scrollY, progress) {
  await scrollToState(page, scrollY, progress);
  await target.screenshot({ path: outPath });
}

(async () => {
  const opts = parseArgs(process.argv);
  fs.mkdirSync(opts.out, { recursive: true });

  const isRootSelector = ["html", "body", ":root", "page"].includes(opts.selector.toLowerCase());
  const viewport = isRootSelector
    ? { width: Math.round(opts.width), height: Math.round(opts.height) }
    : { width: Math.max(Math.round(opts.width) + 96, 640), height: Math.max(Math.round(opts.height) + 200, 640) };

  const browser = await launchChromium("motion_capture", {
    args: ["--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--hide-scrollbars"],
  });
  const pageErrors = [];
  const consoleErrors = [];
  let loopEndCaptured = false;
  let detProbeCaptured = false;
  let paramsApplied = false;
  let scrollMaxPx = null;
  let inspectCaptures = [];
  let inspectMesh = null;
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
      if (window.film && window.film.ready) {
        await window.film.ready;
      }
      await new Promise((r) => requestAnimationFrame(() => r()));
    });

    if (opts.paramsObj !== null) {
      const hasSetParams = await page.evaluate(
        () => Boolean(window.film && typeof window.film.setParams === "function")
      );
      if (!hasSetParams) {
        fatalMessage = "motion_capture: page does not expose window.film.setParams(overrides)";
      } else {
        await page.evaluate(async (p) => {
          await window.film.setParams(p);
          await new Promise((r) => requestAnimationFrame(() => r()));
        }, opts.paramsObj);
        paramsApplied = true;
      }
    }

    if (!fatalMessage && !opts.scroll) {
      const hasDriver = await page.evaluate(
        () => (window.film && typeof window.film.frame === "function") || typeof window.seek === "function"
      );
      if (!hasDriver) {
        const errs = [...pageErrors, ...consoleErrors];
        const suffix = errs.length ? ` (${errs.join("; ")})` : "";
        fatalMessage = `motion_capture: page does not expose window.film.frame(t) or window.seek(tSec)${suffix}`;
      }
    }

    let target = page;
    if (!fatalMessage && !isRootSelector) {
      const loc = page.locator(opts.selector).first();
      if ((await loc.count()) === 0) {
        fatalMessage = `motion_capture: selector not found: ${opts.selector}`;
      } else {
        target = loc;
      }
    }

    if (!fatalMessage && opts.inspect) {
      await stepFrame(page, opts.tSec);
      inspectMesh = await page.evaluate(async (t) => {
        if (window.film && typeof window.film.inspect === "function") {
          return await window.film.inspect(t);
        }
        return null;
      }, opts.tSec);

      for (const view of opts.views) {
        if (fatalMessage) break;
        for (const mode of opts.modes) {
          if (view !== "default" || mode !== "shaded") {
            const viewOk = await page.evaluate(async ({ v, m }) => {
              if (!window.film || typeof window.film.setView !== "function") return false;
              return Boolean(await window.film.setView(v, m));
            }, { v: view, m: mode });
            if (!viewOk) {
              fatalMessage = `motion_capture: page does not support view=${view} mode=${mode}`;
              break;
            }
          } else {
            await page.evaluate(async ({ v, m }) => {
              if (window.film && typeof window.film.setView === "function") {
                await window.film.setView(v, m);
              }
            }, { v: view, m: mode });
          }
          const fname = `view_${view}_${mode}.png`;
          await captureAt(page, target, path.join(opts.out, fname), opts.tSec);
          inspectCaptures.push({ view, mode, file: fname });
        }
      }
    } else if (!fatalMessage && opts.scroll) {
      scrollMaxPx = opts.scrollMaxPx !== null
        ? opts.scrollMaxPx
        : await page.evaluate(() => Math.max(0, document.documentElement.scrollHeight - window.innerHeight));

      for (let i = 0; i < opts.frames; i++) {
        const progress = opts.frames > 1 ? i / (opts.frames - 1) : 0;
        const y = Math.round(progress * scrollMaxPx);
        const fname = `f_${String(i + 1).padStart(5, "0")}.png`;
        await captureAtScroll(page, target, path.join(opts.out, fname), y, progress);
      }

      if (opts.loopEndSec !== null) {
        await captureAtScroll(page, target, path.join(opts.out, "f_loop_end.png"), scrollMaxPx, 1.0);
        loopEndCaptured = true;
      }

      if (opts.determinismFrame !== null) {
        if (opts.frames === 1) await scrollToState(page, Math.min(scrollMaxPx, 100), 1);
        const probeProgress = opts.frames > 1 ? (opts.determinismFrame - 1) / (opts.frames - 1) : 0;
        const probeY = Math.round(probeProgress * scrollMaxPx);
        const probeSec = (opts.determinismFrame - 1) / opts.fps;
        await captureAtScroll(page, target, path.join(opts.out, "f_det_probe.png"), probeY, probeProgress);
        fs.writeFileSync(
          path.join(opts.out, "f_det_probe.json"),
          JSON.stringify(
            {
              frame: opts.determinismFrame,
              t_sec: probeSec,
              scroll_y: probeY,
              scroll_progress: probeProgress,
            },
            null,
            2
          ) + "\n",
          "utf-8"
        );
        detProbeCaptured = true;
      }
    } else if (!fatalMessage) {
      for (let i = 0; i < opts.frames; i++) {
        const tSec = i / opts.fps;
        const fname = `f_${String(i + 1).padStart(5, "0")}.png`;
        await captureAt(page, target, path.join(opts.out, fname), tSec);
      }

      if (opts.loopEndSec !== null) {
        await captureAt(page, target, path.join(opts.out, "f_loop_end.png"), opts.loopEndSec);
        loopEndCaptured = true;
      }

      if (opts.determinismFrame !== null) {
        if (opts.frames === 1 && opts.loopEndSec === null) await stepFrame(page, 1 / opts.fps);
        const probeSec = (opts.determinismFrame - 1) / opts.fps;
        await captureAt(page, target, path.join(opts.out, "f_det_probe.png"), probeSec);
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
  const printErrors = () => {
    for (const e of pageErrors) console.error(`pageerror: ${e}`);
    for (const e of consoleErrors) console.error(`console.error: ${e}`);
  };
  if (opts.inspect) {
    const report = {
      ok,
      inspect: true,
      t_sec: opts.tSec,
      width: opts.width,
      height: opts.height,
      selector: opts.selector,
      params_applied: paramsApplied,
      captures: inspectCaptures,
      mesh: inspectMesh,
      page_errors: pageErrors,
      console_errors: consoleErrors,
    };
    if (opts.json) console.log(JSON.stringify(report, null, 2));
    else {
      console.log(`inspect  ${inspectCaptures.length} capture(s) @ t=${opts.tSec}s -> ${opts.out}`);
      if (!ok) printErrors();
    }
    process.exit(ok ? 0 : 1);
  }

  const report = {
    ok,
    frames: opts.frames,
    fps: opts.fps,
    width: opts.width,
    height: opts.height,
    selector: opts.selector,
    scroll: opts.scroll,
    scroll_max_px: scrollMaxPx,
    params_applied: paramsApplied,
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
    if (loopEndCaptured) console.log(`captured loop end @ ${opts.loopEndSec}s -> f_loop_end.png`);
    if (detProbeCaptured) console.log(`captured determinism probe @ frame ${opts.determinismFrame} -> f_det_probe.png`);
    if (!ok) printErrors();
  }
  process.exit(ok ? 0 : 1);
})();
