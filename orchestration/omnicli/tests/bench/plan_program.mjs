/** Simulated Code Mode program for the offline omnicli token bench.
 *
 * `benchInvoke` stands in for the sandbox's tool binding: the three real tools
 * are served from a JSON snapshot so the same program runs under plain node.
 */
import { readFileSync } from "node:fs";

const PAGE_SIZE = 80;
const CHANNEL = "#freight-ops";
const BUCKETS = ["0-3", "4-7", "8-14", "15+"];
const KNOWN_FLAGS = new Set(["--leak", "--no-region"]);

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
  let calls = 0;

  function page(rows, cursor) {
    const start = cursorStart(cursor);
    const items = rows.slice(start, start + PAGE_SIZE).map((row) => ({ ...row }));
    const next = start + PAGE_SIZE < rows.length ? `p${start / PAGE_SIZE + 1}` : null;
    return { items, next, count: items.length };
  }

  function benchInvoke(tool, args = {}) {
    calls += 1;
    if (tool === "crm_list_accounts") {
      const rows = accounts.filter(
        (account) =>
          (args.tier === undefined || account.tier === args.tier) &&
          (args.region === undefined || account.region === args.region),
      );
      const result = page(rows, args.cursor);
      pages.push(result);
      return result;
    }
    if (tool === "freight_list_shipments") {
      const rows = shipments.filter(
        (shipment) => args.status === undefined || shipment.status === args.status,
      );
      const result = page(rows, args.cursor);
      pages.push(result);
      return result;
    }
    if (tool === "messaging_post") {
      if (typeof args.channel !== "string" || typeof args.text !== "string") throw new Error("messaging_post needs channel and text");
      return { ok: true, channel: args.channel, text: args.text };
    }
    throw new Error(`unknown tool: ${tool}`);
  }

  return { benchInvoke, pages, callCount: () => calls };
}

function runProgram(snapshot, options = {}) {
  const backend = makeBackend(snapshot);
  const { benchInvoke } = backend;

  const accountIds = new Set();
  const inRegion = options.noRegion ? () => true : (account) => account.region === "EMEA";
  let accountPages = 0;
  let cursor = null;
  for (;;) {
    const args = cursor !== null ? { cursor } : {};
    const result = benchInvoke("crm_list_accounts", args);
    accountPages += 1;
    for (const account of result.items) {
      if (account.tier === "platinum" && inRegion(account)) accountIds.add(account.id);
    }
    cursor = result.next;
    if (cursor === null) break;
  }

  const byBucket = tally();
  let shipmentPages = 0;
  cursor = null;
  for (;;) {
    const args = cursor !== null ? { cursor } : {};
    const result = benchInvoke("freight_list_shipments", args);
    shipmentPages += 1;
    for (const shipment of result.items) {
      if (shipment.status === "customs_hold" && accountIds.has(shipment.account_id)) {
        byBucket[bucketOf(shipment.days_held)] += 1;
      }
    }
    cursor = result.next;
    if (cursor === null) break;
  }

  const total = totalOf(byBucket);
  const text =
    `customs holds: total=${total} ` +
    `0-3=${byBucket["0-3"]} 4-7=${byBucket["4-7"]} ` +
    `8-14=${byBucket["8-14"]} 15+=${byBucket["15+"]}`;
  benchInvoke("messaging_post", { channel: CHANNEL, text });

  return {
    answer: { total, by_bucket: byBucket, channel: CHANNEL },
    pages: backend.pages,
    calls: backend.callCount(),
    accountPages,
    shipmentPages,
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

function selftest() {
  const snapshot = fixture();
  const expected = naiveAnswer(snapshot);

  const run = runProgram(snapshot, {});
  const plain = assemble(run, false);
  if (JSON.stringify(plain.data) !== JSON.stringify(expected)) {
    throw new Error(`answer ${JSON.stringify(plain.data)} != naive ${JSON.stringify(expected)}`);
  }

  const pages = run.pages.length;
  if (run.accountPages < 2 || run.shipmentPages < 2) {
    throw new Error(`fixture too small: accounts=${run.accountPages} shipments=${run.shipmentPages}`);
  }
  if (pages !== run.accountPages + run.shipmentPages) {
    throw new Error(`pages ${pages} != account + shipment ${run.accountPages + run.shipmentPages}`);
  }
  if (run.calls !== run.accountPages + run.shipmentPages + 1) {
    throw new Error(`calls ${run.calls} != pages + post ${pages + 1}`);
  }

  const leaked = assemble(runProgram(snapshot, {}), true);
  if (!Array.isArray(leaked.data.pages) || leaked.data.pages.length !== pages) {
    throw new Error(`leak pages ${leaked.data?.pages?.length} != ${pages}`);
  }
  if (leaked.data.total !== expected.total || JSON.stringify(leaked.data.by_bucket) !== JSON.stringify(expected.by_bucket)) {
    throw new Error("leak answer differs from naive");
  }
  if (leaked.calls !== plain.calls) throw new Error(`leak calls ${leaked.calls} != ${plain.calls}`);

  process.stdout.write(`selftest ok pages=${pages} calls=${plain.calls}\n`);
  return 0;
}

function main(argv) {
  if (argv.includes("--selftest")) return selftest();

  const flags = argv.filter((arg) => arg.startsWith("--"));
  for (const flag of flags) if (!KNOWN_FLAGS.has(flag)) throw new Error(`unknown flag: ${flag}`);
  const [file] = argv.filter((arg) => !arg.startsWith("--"));
  if (!file) throw new Error("usage: node plan_program.mjs <data.json> [--leak] [--no-region]");

  const snapshot = JSON.parse(readFileSync(file, "utf8"));
  const options = { leak: flags.includes("--leak"), noRegion: flags.includes("--no-region") };
  const output = assemble(runProgram(snapshot, options), options.leak);
  process.stdout.write(`${JSON.stringify(output)}\n`);
  return 0;
}

try {
  process.exitCode = main(process.argv.slice(2));
} catch (error) {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
