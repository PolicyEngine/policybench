import { afterEach, beforeEach, expect, test } from "bun:test";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  copyFileSync,
  existsSync,
  lstatSync,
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

let sandbox: string;
let root: string;
let src: string;
let cache: string;

function cached(artifact: typeof live) {
  return join(cache, `dashboard-data-${artifact.sha256.slice(0, 16)}.json`);
}

beforeEach(() => {
  sandbox = mkdtempSync(join(tmpdir(), "policybench-snapshot-"));
  root = join(sandbox, "app");
  src = join(root, "src");
  cache = join(root, ".cache");
  mkdirSync(root);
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
  writeFileSync(
    join(src, "judgeNoteErrata.json"),
    JSON.stringify({ release: "another-release", digest: "", entries: [] }),
  );
  writeFileSync(
    join(src, "rewrittenExplanations.json"),
    JSON.stringify({ release: "another-release", digest: "", explanations: {} }),
  );
  writeFileSync(cached(live), payload);
  writeFileSync(cached(archive), archivedPayload);
  writeFileSync(
    join(root, "offline.js"),
    'globalThis.fetch = () => { throw new Error("unexpected fetch") }',
  );
});

afterEach(() => rmSync(sandbox, { recursive: true, force: true }));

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
    expect(Object.keys(summary)[0]).toBe("source");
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
  const staleCache = join(cache, "dashboard-data-1234567890abcdef.json");
  const staleSummary = join(src, "data-summary.0_9.json");
  writeFileSync(join(src, "data.json"), local);
  writeFileSync(staleCache, "{}");
  writeFileSync(staleSummary, "{}");
  prepare();
  const { source } = JSON.parse(readFileSync(join(src, "data-summary.json"), "utf8"));
  expect(source.versionId).toBe("1.1");
  expect(source.artifactSha256).toBe(createHash("sha256").update(local).digest("hex"));
  expect(source.artifactTag).toBeNull();
  const archived = JSON.parse(readFileSync(join(src, "data-summary.1_0.json"), "utf8"));
  expect(archived.source).toEqual({
    versionId: "1.0",
    artifactSha256: archive.sha256,
    artifactTag: archive.tag,
    generatedAt: expect.any(String),
  });
  expect(existsSync(cached(live))).toBe(true);
  expect(existsSync(cached(archive))).toBe(true);
  expect(existsSync(staleCache)).toBe(false);
  expect(existsSync(staleSummary)).toBe(false);
});

test("a local export succeeds without src/data.artifact.json and prunes unreferenced caches", () => {
  const local = payload + "  ";
  const staleCache = join(cache, "dashboard-data-1234567890abcdef.json");
  rmSync(join(src, "data.artifact.json"));
  writeFileSync(join(src, "data.json"), local);
  writeFileSync(staleCache, "{}");
  prepare();
  const { source } = JSON.parse(readFileSync(join(src, "data-summary.json"), "utf8"));
  expect(source.versionId).toBe("1.1");
  expect(source.artifactSha256).toBe(createHash("sha256").update(local).digest("hex"));
  expect(source.artifactTag).toBeNull();
  const archived = JSON.parse(readFileSync(join(src, "data-summary.1_0.json"), "utf8"));
  expect(archived.source.artifactSha256).toBe(archive.sha256);
  expect(archived.source.artifactTag).toBe(archive.tag);
  expect(existsSync(cached(archive))).toBe(true);
  expect(existsSync(cached(live))).toBe(false);
  expect(existsSync(staleCache)).toBe(false);
});

test("a missing live pointer fails before pruning stale files", () => {
  const staleCache = join(cache, "dashboard-data-1234567890abcdef.json");
  const staleSummary = join(src, "data-summary.0_9.json");
  rmSync(join(src, "data.artifact.json"));
  writeFileSync(staleCache, "{}");
  writeFileSync(staleSummary, "{}");
  expect(prepare).toThrow("is missing");
  expect(existsSync(staleCache)).toBe(true);
  expect(existsSync(staleSummary)).toBe(true);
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

test("promoting a non-default version to default prunes its stale slugged summary", () => {
  prepare();
  const oldSlugSummary = join(src, "data-summary.1_0.json");
  expect(existsSync(oldSlugSummary)).toBe(true);

  writeFileSync(
    join(src, "data.versions.json"),
    JSON.stringify({ ...registry, default: "1.0" }),
  );
  prepare();
  expect(existsSync(oldSlugSummary)).toBe(false);
  const promoted = JSON.parse(readFileSync(join(src, "data-summary.json"), "utf8"));
  expect(promoted.source).toEqual({
    versionId: "1.0",
    artifactSha256: archive.sha256,
    artifactTag: archive.tag,
    generatedAt: expect.any(String),
  });
  const demoted = JSON.parse(readFileSync(join(src, "data-summary.1_1.json"), "utf8"));
  expect(demoted.source).toEqual({
    versionId: "1.1",
    artifactSha256: live.sha256,
    artifactTag: live.tag,
    generatedAt: expect.any(String),
  });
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
  const other = join(sandbox, "other");
  renameSync(cache, other);
  symlinkSync(other, cache, "dir");
  const stale = join(other, "dashboard-data-1234567890abcdef.json");
  writeFileSync(stale, "{}");
  prepare();
  expect(existsSync(stale)).toBe(true);
});

test("cleanup skips symlink entries inside cache and src while pruning regular files", () => {
  const other = join(sandbox, "other");
  mkdirSync(other);
  const targetCache = join(other, "target-cache.json");
  const targetSummary = join(other, "target-summary.json");
  writeFileSync(targetCache, "{}");
  writeFileSync(targetSummary, "{}");

  const linkCache = join(cache, "dashboard-data-1234567890abcdef.json");
  const linkSummary = join(src, "data-summary.0_9.json");
  symlinkSync(targetCache, linkCache);
  symlinkSync(targetSummary, linkSummary);

  const regularCache = join(cache, "dashboard-data-fedcba0987654321.json");
  const regularSummary = join(src, "data-summary.0_8.json");
  writeFileSync(regularCache, "{}");
  writeFileSync(regularSummary, "{}");

  prepare();
  expect(existsSync(regularCache)).toBe(false);
  expect(existsSync(regularSummary)).toBe(false);
  expect(lstatSync(linkCache).isSymbolicLink()).toBe(true);
  expect(lstatSync(linkSummary).isSymbolicLink()).toBe(true);
  expect(existsSync(targetCache)).toBe(true);
  expect(existsSync(targetSummary)).toBe(true);
});

test("provenance stamp stays authoritative and first even if split summary includes source", () => {
  const realLib = fileURLToPath(new URL("../src/lib", import.meta.url));
  rmSync(join(src, "lib"));
  mkdirSync(join(src, "lib"));
  symlinkSync(join(realLib, "dataArtifact.ts"), join(src, "lib", "dataArtifact.ts"));
  symlinkSync(join(realLib, "dataVersions.ts"), join(src, "lib", "dataVersions.ts"));
  for (const file of ["judgeNoteErrata.ts", "rewrittenExplanations.ts"]) {
    symlinkSync(join(realLib, file), join(src, "lib", file));
  }
  writeFileSync(
    join(src, "lib", "explanations.ts"),
    [
      `import { splitDashboardExplanations as realSplit } from ${JSON.stringify(join(realLib, "explanations.ts"))};`,
      "export function splitDashboardExplanations(bundle: Parameters<typeof realSplit>[0]) {",
      "  const out = realSplit(bundle);",
      '  return { ...out, summary: { ...out.summary, source: "forged" } };',
      "}",
      "",
    ].join("\n"),
  );

  prepare();
  const summary = JSON.parse(readFileSync(join(src, "data-summary.json"), "utf8"));
  expect(Object.keys(summary)[0]).toBe("source");
  expect(summary.source).toEqual({
    versionId: "1.1",
    artifactSha256: live.sha256,
    artifactTag: live.tag,
    generatedAt: expect.any(String),
  });
});
