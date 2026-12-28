import { execFileSync } from "child_process";
import fs from "fs";
import { createRequire } from "module";
import os from "os";
import path from "path";

const require = createRequire(import.meta.url);
const CHROME_ENV_VARS = ["DESIGN_PACK_CHROME", "CHROME_PATH", "AGENT_BROWSER_CHROME"];

function isExecutableFile(filePath) {
  try {
    return fs.statSync(filePath).isFile() && (fs.accessSync(filePath, fs.constants.X_OK), true);
  } catch {
    return false;
  }
}

function compareChromeDirs(a, b) {
  const pa = a.replace(/^chrome-/, "").split(".").map((n) => Number.parseInt(n, 10) || 0);
  const pb = b.replace(/^chrome-/, "").split(".").map((n) => Number.parseInt(n, 10) || 0);
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i++) {
    const diff = (pb[i] ?? 0) - (pa[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return b.localeCompare(a);
}

function globalNodeModulesDir() {
  try {
    const out = execFileSync("npm", ["root", "-g"], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    return out || null;
  } catch {
    return null;
  }
}

export function loadPlaywright(label) {
  const pkgs = ["playwright", "playwright-core"];
  const roots = (process.env.NODE_PATH || "").split(path.delimiter).filter(Boolean);
  const npmRoot = globalNodeModulesDir();
  if (npmRoot) roots.push(npmRoot);
  const candidates = [...pkgs, ...roots.flatMap((r) => pkgs.map((p) => path.join(r, p)))];
  for (const id of candidates) {
    try {
      return require(id);
    } catch {
      continue;
    }
  }
  console.error(`${label}: could not load playwright module`);
  process.exit(3);
}

export function resolveChromiumExecutable() {
  for (const name of CHROME_ENV_VARS) {
    const val = process.env[name]?.trim();
    if (val && isExecutableFile(val)) return val;
  }
  const cacheDir = path.join(os.homedir(), ".agent-browser", "browsers");
  let entries = [];
  try {
    entries = fs.readdirSync(cacheDir).filter((e) => e.startsWith("chrome-"));
  } catch {
    return null;
  }
  entries.sort(compareChromeDirs);
  for (const entry of entries) {
    const bin = path.join(cacheDir, entry, "chrome");
    if (isExecutableFile(bin)) return bin;
  }
  return null;
}

export async function launchChromium(label, { args = [] } = {}) {
  const playwright = loadPlaywright(label);
  const executablePath = resolveChromiumExecutable();
  const launchOpts = executablePath ? { executablePath, args } : { args };
  try {
    return await playwright.chromium.launch(launchOpts);
  } catch (err) {
    const firstLine = String(err?.message || err).split("\n")[0];
    console.error(`${label}: could not launch chromium: ${firstLine}`);
    process.exit(3);
  }
}
