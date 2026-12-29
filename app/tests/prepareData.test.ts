import { expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

test.each(["1e400", "-1e400"])("prepare-data rejects %s before writing the summary", (token) => {
  const appRoot = mkdtempSync(join(tmpdir(), "policybench-prepare-data-"));
  try {
    const src = join(appRoot, "src");
    const script = join(appRoot, "scripts", "prepare-data.ts");
    mkdirSync(src);
    mkdirSync(join(appRoot, "scripts"));
    copyFileSync(new URL("../scripts/prepare-data.ts", import.meta.url), script);
    symlinkSync(fileURLToPath(new URL("../src/lib", import.meta.url)), join(src, "lib"), "dir");
    for (const file of [
      "model-serving-config.json",
      "judgeNoteErrata.json",
      "rewrittenExplanations.json",
    ]) {
      copyFileSync(new URL(`../src/${file}`, import.meta.url), join(src, file));
    }
    const version = { id: "1.1", label: "1.1", description: "Fixture", artifact: { pointer: "live" } };
    writeFileSync(
      join(src, "data.versions.json"),
      JSON.stringify({ version: 1, default: version.id, versions: [version] }),
    );
    const fixture = readFileSync(
      new URL("./fixtures/dashboard-overflow.json", import.meta.url),
      "utf8",
    );
    writeFileSync(join(src, "data.json"), fixture.replace("1e400", token));

    const result = spawnSync(process.execPath, [script], { encoding: "utf8" });

    expect(result.status).toBe(1);
    expect(result.stderr).toContain(`${join(src, "data.json")}: non-finite number at key "exact"`);
    expect(existsSync(join(src, "data-summary.json"))).toBe(false);
  } finally {
    rmSync(appRoot, { recursive: true, force: true });
  }
});
