import { readFileSync } from "node:fs";
import { CodemodeSandbox, loadQuickJSWasm } from "@earendil-works/pi-codemode";

const PAGE_SIZE = 80;
const CHANNEL = "#freight-ops";
const BUCKETS = ["0-3", "4-7", "8-14", "15+"];
const LIST_TOOLS = new Set(["crm_list_accounts", "freight_list_shipments"]);
const KNOWN_FLAGS = new Set(["--leak", "--no-region"]);
const MEMORY_LIMIT_BYTES = 256 * 1024 * 1024;

const tally = () => Object.fromEntries(BUCKETS.map((name) => [name, 0]));
const totalOf = (byBucket) => BUCKETS.reduce((sum, name) => sum + byBucket[name], 0);

function bucketOf(daysHeld) {
  if (daysHeld <= 3) return "0-3";
  if (daysHeld <= 7) return "4-7";
  if (daysHeld <= 14) return "8-14";
  return "15+";
}

function cursorStart(cursor) {
  if (cursor === undefined || cursor === null) return 0;
  const match = /^p(\d+)$/.exec(String(cursor));
  if (!match) throw new Error(`malformed cursor: ${cursor}`);
  return Number(match[1]) * PAGE_SIZE;
}

function makeBackend(snapshot) {
  const { accounts, shipments } = snapshot;
  if (!Array.isArray(accounts) || !Array.isArray(shipments)) {
    throw new Error("snapshot needs accounts and shipments arrays");
  }

  const pages = [];
  const pagesByTool = { crm_list_accounts: 0, freight_list_shipments: 0 };
  let calls = 0;

  function page(rows, cursor) {
    const start = cursorStart(cursor);
    const items = rows.slice(start, start + PAGE_SIZE).map((row) => ({ ...row }));
    const next = start + PAGE_SIZE < rows.length ? `p${start / PAGE_SIZE + 1}` : null;
    return { items, next, count: items.length };
  }

  const handlers = {
    crm_list_accounts(args) {
      const rows = accounts.filter(
        (account) =>
          (args.tier === undefined || account.tier === args.tier) &&
          (args.region === undefined || account.region === args.region),
      );
      return page(rows, args.cursor);
    },
    freight_list_shipments(args) {
      const rows = shipments.filter(
        (shipment) => args.status === undefined || shipment.status === args.status,
      );
      return page(rows, args.cursor);
    },
    messaging_post(args) {
      if (typeof args.channel !== "string" || typeof args.text !== "string") {
        throw new Error("messaging_post needs channel and text");
      }
      return { ok: true, channel: args.channel, text: args.text };
    },
  };

  const tools = Object.entries(handlers).map(([name, handler]) => ({
    name,
    execute: (rawArgs) => {
      calls += 1;
      const args = rawArgs === null || typeof rawArgs !== "object" ? {} : rawArgs;
      const result = handler(args);
      if (LIST_TOOLS.has(name)) {
        pages.push(result);
        pagesByTool[name] += 1;
      }
      return result;
    },
  }));

  return { tools, pages, pagesByTool, callCount: () => calls };
}

/** The plan body the sandbox runs: page both collections, join, bucket, post, return the answer. */
export function programSource(noRegion) {
  const region = noRegion ? "true" : 'account.region === "EMEA"';
  return [
    `const BUCKETS = ${JSON.stringify(BUCKETS)};`,
    `const tally = () => Object.fromEntries(BUCKETS.map((name) => [name, 0]));`,
    `const bucketOf = (days) => (days <= 3 ? "0-3" : days <= 7 ? "4-7" : days <= 14 ? "8-14" : "15+");`,
    `const elite = new Set();`,
    `let cursor = null;`,
    `for (;;) {`,
    `  const page = await tools.crm_list_accounts(cursor === null ? {} : { cursor });`,
    `  for (const account of page.items) {`,
    `    if (account.tier === "platinum" && ${region}) elite.add(account.id);`,
    `  }`,
    `  cursor = page.next;`,
    `  if (cursor === null) break;`,
    `}`,
    `const byBucket = tally();`,
    `cursor = null;`,
    `for (;;) {`,
    `  const page = await tools.freight_list_shipments(cursor === null ? {} : { cursor });`,
    `  for (const shipment of page.items) {`,
    `    if (shipment.status === "customs_hold" && elite.has(shipment.account_id)) {`,
    `      byBucket[bucketOf(shipment.days_held)] += 1;`,
    `    }`,
    `  }`,
    `  cursor = page.next;`,
    `  if (cursor === null) break;`,
    `}`,
    `const total = BUCKETS.reduce((sum, name) => sum + byBucket[name], 0);`,
    `const counts = BUCKETS.map((name) => name + "=" + byBucket[name]).join(" ");`,
    `await tools.messaging_post({ channel: ${JSON.stringify(CHANNEL)}, text: "customs holds: total=" + total + " " + counts });`,
    `return { total: total, by_bucket: byBucket, channel: ${JSON.stringify(CHANNEL)} };`,
  ].join("\n");
}

async function runSandbox(snapshot, options = {}) {
  const backend = makeBackend(snapshot);
  const sandbox = new CodemodeSandbox({
    tools: backend.tools,
    memoryLimitBytes: MEMORY_LIMIT_BYTES,
    wasm: loadQuickJSWasm(),
  });

  let result;
  try {
    result = await sandbox.execute(programSource(options.noRegion === true));
  } finally {
    await sandbox.close();
  }

  if (!result.ok) {
    throw new Error(`sandbox ${result.error.kind} failure: ${result.error.message}`);
  }
  if (result.calls.length !== backend.callCount()) {
    throw new Error(`sandbox recorded ${result.calls.length} calls, backend served ${backend.callCount()}`);
  }
  const answer = result.value;
  if (
    answer === null ||
    typeof answer !== "object" ||
    typeof answer.total !== "number" ||
    typeof answer.by_bucket !== "object" ||
    typeof answer.channel !== "string"
  ) {
    throw new Error(`sandbox returned no answer object: ${JSON.stringify(answer)}`);
  }

  return {
    answer: {
      total: answer.total,
      by_bucket: Object.fromEntries(BUCKETS.map((name) => [name, answer.by_bucket[name]])),
      channel: answer.channel,
    },
    pages: backend.pages,
    pagesByTool: backend.pagesByTool,
    calls: result.calls.length,
  };
}

function assemble(result, leak) {
  const data = leak ? { ...result.answer, pages: result.pages } : result.answer;
  return { ok: true, data, calls: result.calls };
}

function fixture() {
  const accounts = [];
  for (let index = 0; index < 100; index += 1) {
    const id = `acct_${String(index + 1).padStart(5, "0")}`;
    const tier = index < 85 ? "platinum" : index < 93 ? "gold" : "silver";
    const region = index < 85 ? "EMEA" : index < 93 ? (index % 2 === 0 ? "AMER" : "APAC") : "EMEA";
    accounts.push({ id, name: `Account ${index}`, tier, region });
  }
  const statuses = ["customs_hold", "in_transit", "delivered", "cancelled"];
  const shipments = Array.from({ length: 400 }, (_, index) => ({
    id: `shp_${String(index + 1).padStart(5, "0")}`,
    account_id: accounts[(index * 7) % accounts.length].id,
    status: statuses[index % statuses.length],
    days_held: (index * 3) % 31,
    value_usd: 1000 + index * 17,
  }));
  return { accounts, shipments };
}

function naiveAnswer({ accounts, shipments }) {
  const elite = new Set(
    accounts.filter((a) => a.tier === "platinum" && a.region === "EMEA").map((a) => a.id),
  );
  const by_bucket = tally();
  for (const shipment of shipments) {
    if (shipment.status === "customs_hold" && elite.has(shipment.account_id)) {
      by_bucket[bucketOf(shipment.days_held)] += 1;
    }
  }
  return { total: totalOf(by_bucket), by_bucket, channel: CHANNEL };
}

async function selftest() {
  const snapshot = fixture();
  const expected = naiveAnswer(snapshot);

  const run = await runSandbox(snapshot, {});
  const plain = assemble(run, false);
  if (JSON.stringify(plain.data) !== JSON.stringify(expected)) {
    throw new Error(`answer ${JSON.stringify(plain.data)} != naive ${JSON.stringify(expected)}`);
  }

  const pages = run.pages.length;
  if (run.pagesByTool.crm_list_accounts < 2 || run.pagesByTool.freight_list_shipments < 2) {
    throw new Error(
      `fixture too small: accounts=${run.pagesByTool.crm_list_accounts} shipments=${run.pagesByTool.freight_list_shipments}`,
    );
  }
  if (pages !== run.pagesByTool.crm_list_accounts + run.pagesByTool.freight_list_shipments) {
    throw new Error(
      `pages ${pages} != account + shipment ${run.pagesByTool.crm_list_accounts + run.pagesByTool.freight_list_shipments}`,
    );
  }
  if (run.calls !== pages + 1) {
    throw new Error(`calls ${run.calls} != pages + post ${pages + 1}`);
  }

  const leaked = assemble(await runSandbox(snapshot, {}), true);
  if (!Array.isArray(leaked.data.pages) || leaked.data.pages.length !== pages) {
    throw new Error(`leak pages ${leaked.data?.pages?.length} != ${pages}`);
  }
  if (
    leaked.data.total !== expected.total ||
    JSON.stringify(leaked.data.by_bucket) !== JSON.stringify(expected.by_bucket)
  ) {
    throw new Error("leak answer differs from naive");
  }
  if (leaked.calls !== plain.calls) throw new Error(`leak calls ${leaked.calls} != ${plain.calls}`);

  const repeat = assemble(await runSandbox(snapshot, {}), false);
  if (JSON.stringify(repeat) !== JSON.stringify(plain)) {
    throw new Error("repeated run is not byte-identical");
  }

  process.stdout.write(`selftest ok pages=${pages} calls=${plain.calls}\n`);
  return 0;
}

async function main(argv) {
  if (argv.includes("--selftest")) return selftest();

  const flags = argv.filter((arg) => arg.startsWith("--"));
  for (const flag of flags) if (!KNOWN_FLAGS.has(flag)) throw new Error(`unknown flag: ${flag}`);
  const [file] = argv.filter((arg) => !arg.startsWith("--"));
  if (!file) throw new Error("usage: node plan_program.mjs <data.json> [--leak] [--no-region]");

  const snapshot = JSON.parse(readFileSync(file, "utf8"));
  const options = { leak: flags.includes("--leak"), noRegion: flags.includes("--no-region") };
  const output = assemble(await runSandbox(snapshot, options), options.leak);
  process.stdout.write(`${JSON.stringify(output)}\n`);
  return 0;
}

try {
  process.exitCode = await main(process.argv.slice(2));
} catch (error) {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
