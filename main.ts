// Sandbox entrypoint: copy the bind receipt to /output/PREDICTED.json.
// The live bot (bot.py) runs outside the sandbox; grading has no network
// and no secrets, so this only hands make.fun the PREDICTED.json binding.

import { copyFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";

const sourceDir = process.env.MAKEFUN_BOT_DIR ?? "/bot";
const outputDir = process.env.MAKEFUN_OUTPUT_DIR ?? "/output";

mkdirSync(outputDir, { recursive: true });
try {
  copyFileSync(join(sourceDir, "PREDICTED.json"), join(outputDir, "PREDICTED.json"));
} catch (err) {
  console.error(`cannot copy PREDICTED.json: ${(err as Error).message}`);
  process.exit(1);
}
