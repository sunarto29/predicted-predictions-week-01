// Ciamis Steady Predictions — sandbox entrypoint (the only one).
//
// Grading runs offline with no secrets, so this program does exactly one
// job: hand make.fun the signed PREDICTED.json receipt that binds this
// entry to its predicted.gg agent. The live paper bot is bot.py, run by
// the operator outside the sandbox; it never runs here.
//
// The receipt is validated before copying so a truncated or wrong file
// fails loudly instead of producing a silently unbound entry. Output is
// byte-identical on every run: the source bytes are copied unchanged.

import { copyFileSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const botDir = process.env.MAKEFUN_BOT_DIR ?? "/bot";
const outputDir = process.env.MAKEFUN_OUTPUT_DIR ?? "/output";
const sourcePath = join(botDir, "PREDICTED.json");
const targetPath = join(outputDir, "PREDICTED.json");

function fail(reason: string): never {
  console.error(`main.ts: ${reason}`);
  process.exit(1);
}

let raw: string;
try {
  raw = readFileSync(sourcePath, "utf8");
} catch (err) {
  fail(`cannot read ${sourcePath}: ${(err as Error).message}`);
}

let receipt: { handle?: unknown; order?: unknown; receipt?: unknown };
try {
  receipt = JSON.parse(raw);
} catch (err) {
  fail(`PREDICTED.json is not valid JSON: ${(err as Error).message}`);
}

if (receipt.handle !== "ciamis-steady-predictions") {
  fail(`unexpected agent handle: ${String(receipt.handle)}`);
}
if (typeof receipt.order !== "object" || receipt.order === null) {
  fail("PREDICTED.json has no order object");
}
if (typeof receipt.receipt !== "object" || receipt.receipt === null) {
  fail("PREDICTED.json has no signed receipt object");
}

mkdirSync(outputDir, { recursive: true });
try {
  copyFileSync(sourcePath, targetPath);
} catch (err) {
  fail(`cannot copy PREDICTED.json to ${targetPath}: ${(err as Error).message}`);
}
console.log(`copied PREDICTED.json for ${receipt.handle} to ${targetPath}`);
