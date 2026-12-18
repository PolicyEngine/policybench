import { afterEach, beforeEach, expect, test } from "bun:test";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";

import fixture from "./fixtures/dashboard-missing-predictions.json";

const countries = { us: { ...fixture.countries.us, scenarioPredictions: {} } };
const payload = JSON.stringify({ countries });
const archivedPayload = payload + "\n";

function pointer(tag: string, data: string) {
  return {
    version: 1,
    repo: "test/fixture",
    asset: "dashboard-data.json",
    tag,
    url: `https://example.invalid/${tag}`,
    sha256: createHash("sha256").update(data).digest("hex"),
    bytes: Buffer.byteLength(data),
  };
}

const live = pointer("live-release", payload);
const archive = pointer("archive-release", archivedPayload);
const registry = {
  version: 1,
  default: "1.1",
  versions: [
    { id: "1.1", label: "1.1", description: "Live", artifact: { pointer: "live" } },
    { id: "1.0", label: "1.0", description: "Archive", artifact: archive },
  ],
};

let root: string;
let src: string;
let cache: string;

function cached(artifact: typeof live) {
  return join(cache, `dashboard-data-${artifact.sha256.slice(0, 16)}.json`);
}

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "policybench-snapshot-"));
  src = join(root, "src");
  cache = join(root, ".cache");
  mkdirSync(src);
  mkdirSync(cache);
  mkdirSync(join(root, "scripts"));
  copyFileSync(
    new URL("../scripts/prepare-data.ts", import.meta.url),
    join(root, "scripts/prepare-data.ts"),
  );
  symlinkSync(
    fileURLToPath(new URL("../src/lib", import.meta.url)),
    join(src, "lib"),
    "dir",
  );
  writeFileSync(join(src, "model-serving-config.json"), "{}");
  writeFileSync(join(src, "data.artifact.json"), JSON.stringify(live));
  writeFileSync(join(src, "data.versions.json"), JSON.stringify(registry));
  writeFileSync(cached(live), payload);
  writeFileSync(cached(archive), archivedPayload);
  writeFileSync(
    join(root, "offline.js"),
    'globalThis.fetch = () => { throw new Error("unexpected fetch") }',
  );
});

afterEach(() => rmSync(root, { recursive: true, force: true }));

function prepare() {
  return execFileSync(
    process.execPath,
    ["--preload", "./offline.js", "scripts/prepare-data.ts"],
    { cwd: root, encoding: "utf8", stdio: "pipe" },
  );
}

test("each summary identifies the release whose bytes were verified", () => {
  prepare();
  for (const [file, id, artifact] of [
    ["data-summary.json", "1.1", live],
    ["data-summary.1_0.json", "1.0", archive],
  ] as const) {
    const summary = JSON.parse(readFileSync(join(src, file), "utf8"));
    expect(summary.countries).toEqual(countries);
    expect(summary.source).toEqual({
      versionId: id,
      artifactSha256: artifact.sha256,
      artifactTag: artifact.tag,
      generatedAt: expect.any(String),
    });
    const timestamp = summary.source.generatedAt;
    expect(new Date(timestamp).toISOString()).toBe(timestamp);
  }
});

test("a local export identifies its own bytes and has no release tag", () => {
  const local = payload + "  ";
  writeFileSync(join(src, "data.json"), local);
  prepare();
  const { source } = JSON.parse(readFileSync(join(src, "data-summary.json"), "utf8"));
  expect(source.artifactSha256).toBe(createHash("sha256").update(local).digest("hex"));
  expect(source.artifactTag).toBeNull();
  expect(existsSync(cached(live))).toBe(true);
  expect(existsSync(cached(archive))).toBe(true);
});

test("removing a version prunes its cache and summary on the next build", () => {
  const summary = join(src, "data-summary.1_0.json");
  const unrelated = join(cache, "dashboard-data-not-a-hash.json");
  const outside = join(root, basename(cached(archive)));
  writeFileSync(unrelated, "{}");
  writeFileSync(outside, "{}");
  prepare();
  expect(existsSync(summary)).toBe(true);
  expect(existsSync(cached(archive))).toBe(true);

  writeFileSync(
    join(src, "data.versions.json"),
    JSON.stringify({ ...registry, versions: [registry.versions[0]] }),
  );
  const log = prepare();
  expect(log).toContain(basename(cached(archive)));
  expect(existsSync(cached(archive))).toBe(false);
  expect(existsSync(summary)).toBe(false);
  expect(existsSync(cached(live))).toBe(true);
  expect(existsSync(join(src, "data-summary.json"))).toBe(true);
  expect(existsSync(unrelated)).toBe(true);
  expect(existsSync(outside)).toBe(true);
});

test("a failed archive build leaves stale files alone", () => {
  const stale = join(cache, "dashboard-data-1234567890abcdef.json");
  const summary = join(src, "data-summary.0_9.json");
  writeFileSync(stale, "{}");
  writeFileSync(summary, "{}");
  rmSync(cached(archive));
  expect(prepare).toThrow("unexpected fetch");
  expect(existsSync(stale)).toBe(true);
  expect(existsSync(summary)).toBe(true);
});

test("cache cleanup never follows a directory symlink", () => {
  const other = join(root, "other");
  renameSync(cache, other);
  symlinkSync(other, cache, "dir");
  const stale = join(other, "dashboard-data-1234567890abcdef.json");
  writeFileSync(stale, "{}");
  prepare();
  expect(existsSync(stale)).toBe(true);
});
