/**
 * Build-time split of the dashboard payload, for every published dataset
 * version listed in src/data.versions.json.
 *
 * Per-version source resolution order:
 *   1. src/data.json - committed or locally exported payload. Applies to the
 *      default version only, so a local export can stand in for the live data
 *      without re-downloading the archived versions.
 *   2. the version's artifact:
 *        - {"pointer": "live"}    -> src/data.artifact.json (the current pointer)
 *        - an inline release pointer (tag/url/sha256/bytes) for archived versions
 *      The asset is downloaded to .cache/ and verified against its sha256.
 *
 * Emits, per version:
 *   - default version -> src/data-summary.json               (bundled with app)
 *                        public/data/explanations-*.json      (lazy sidecars)
 *   - other versions  -> src/data-summary.<slug>.json         (code-split chunk)
 *                        public/data/<slug>/explanations-*.json (lazy sidecars)
 *   - live board      -> src/model-serving-config.json        (bundled with app)
 *
 * Check the live summary's source.artifactSha256 against sha256 in src/data.artifact.json.
 *
 * Runs before `next dev` and `next build` (see package.json). Dashboard data
 * outputs are generated and gitignored; the serving configuration refreshes
 * a tracked fallback used when a deployment sees only app/.
 */
import { createHash } from "node:crypto";
import {
  existsSync,
  lstatSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  assertDashboardShape,
  parseArtifactPointer,
  sha256Hex,
  type ArtifactPointer,
} from "../src/lib/dataArtifact";
import {
  isLivePointerRef,
  parseDataVersionRegistry,
  versionSlug,
  type DataVersion,
} from "../src/lib/dataVersions";
import { splitDashboardExplanations } from "../src/lib/explanations";
import {
  withRewrittenExplanations,
  type RewrittenExplanationsFile,
} from "../src/lib/rewrittenExplanations";
import {
  withNoteErrata,
  type JudgeNoteErrataFile,
} from "../src/lib/judgeNoteErrata";
import type { DashboardBundle } from "../src/types";

const appRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const sourcePath = path.join(appRoot, "src", "data.json");
const pointerPath = path.join(appRoot, "src", "data.artifact.json");
const registryPath = path.join(appRoot, "src", "data.versions.json");
const noteErrataPath = path.join(appRoot, "src", "judgeNoteErrata.json");
const rewrittenPath = path.join(appRoot, "src", "rewrittenExplanations.json");
const cacheDir = path.join(appRoot, ".cache");
const srcDir = path.join(appRoot, "src");
const sidecarRoot = path.join(appRoot, "public", "data");
const servingConfigSourcePath = path.join(
  appRoot,
  "..",
  "paper",
  "snapshot",
  "20260501",
  "model_serving_config.json",
);
const servingConfigOutputPath = path.join(
  srcDir,
  "model-serving-config.json",
);

function formatMb(bytes: number): string {
  return `${(bytes / 1_000_000).toFixed(1)}MB`;
}

/**
 * Escape non-ASCII characters like Python's json.dump does. Turbopack's dev
 * JSON-module loader mis-parses multi-byte UTF-8 in imported JSON (the module
 * resolves to undefined), so the bundled summary must stay ASCII-only.
 */
function toAsciiJson(value: unknown): string {
  // Escape every non-ASCII code unit (>= 0x80) like Python's json.dump does.
  return JSON.stringify(value).replace(/[^\x00-\x7f]/g, (char) =>
    `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`,
  );
}

function prepareServingConfiguration(): void {
  if (!existsSync(servingConfigSourcePath)) {
    // Builds that see only app/ (Vercel's root directory) keep the tracked
    // copy; tests/test_snapshot_artifacts.py pins it to the frozen file.
    if (!existsSync(servingConfigOutputPath)) {
      throw new Error(
        `prepare-data: frozen serving configuration is not reachable at ${servingConfigSourcePath} and tracked fallback is missing at ${servingConfigOutputPath}`,
      );
    }
    console.log(
      `prepare-data: frozen serving configuration not reachable at ${servingConfigSourcePath}; keeping tracked ${servingConfigOutputPath}`,
    );
    return;
  }
  const bytes = readFileSync(servingConfigSourcePath);
  const payload = JSON.parse(bytes.toString("utf8")) as {
    models?: unknown;
  };
  if (
    payload === null ||
    typeof payload !== "object" ||
    payload.models === null ||
    typeof payload.models !== "object"
  ) {
    throw new Error(
      `Invalid frozen serving configuration at ${servingConfigSourcePath}`,
    );
  }
  writeFileSync(servingConfigOutputPath, bytes);
  console.log(
    `prepare-data: frozen serving configuration -> ${servingConfigOutputPath}`,
  );
}

function cacheFilename(pointer: ArtifactPointer): string {
  return `dashboard-data-${pointer.sha256.slice(0, 16)}.json`;
}

async function fetchFromPointer(
  pointer: ArtifactPointer,
): Promise<{ bytes: Buffer; origin: string }> {
  const cachePath = path.join(cacheDir, cacheFilename(pointer));

  if (existsSync(cachePath)) {
    const cached = readFileSync(cachePath);
    if ((await sha256Hex(cached)) === pointer.sha256) {
      return { bytes: cached, origin: `${cachePath} (cached)` };
    }
    console.warn(`prepare-data: cache at ${cachePath} is stale, re-downloading`);
  }

  console.log(
    `prepare-data: downloading ${pointer.url} (${formatMb(pointer.bytes)})`,
  );
  const response = await fetch(pointer.url);
  if (!response.ok) {
    throw new Error(
      `Failed to download dashboard artifact: HTTP ${response.status} from ` +
        pointer.url,
    );
  }
  const bytes = Buffer.from(await response.arrayBuffer());
  const digest = await sha256Hex(bytes);
  if (digest !== pointer.sha256) {
    throw new Error(
      `Downloaded artifact hash mismatch for ${pointer.url}: expected ` +
        `${pointer.sha256}, got ${digest}. Refusing to use it.`,
    );
  }
  mkdirSync(cacheDir, { recursive: true });
  writeFileSync(cachePath, bytes);
  return { bytes, origin: pointer.url };
}

function resolvePointer(version: DataVersion, local: boolean): ArtifactPointer | null {
  if (!isLivePointerRef(version.artifact)) return version.artifact;
  if (!existsSync(pointerPath)) {
    if (local) return null;
    throw new Error(
      `prepare-data: version uses {"pointer": "live"} but ${pointerPath} ` +
        "is missing.",
    );
  }
  return parseArtifactPointer(JSON.parse(readFileSync(pointerPath, "utf8")));
}

async function buildVersion(
  version: DataVersion,
  isDefault: boolean,
  pointer: ArtifactPointer | null,
): Promise<string> {
  const { bytes, origin } = pointer
    ? await fetchFromPointer(pointer)
    : { bytes: readFileSync(sourcePath), origin: sourcePath };
  const bundle: unknown = JSON.parse(bytes.toString("utf8"), (key, value) => {
    if (typeof value === "number" && !Number.isFinite(value)) {
      throw new Error(`${origin}: non-finite number at key "${key}"`);
    }
    return value;
  });
  assertDashboardShape(bundle, `${origin} (version ${version.id})`);
  const { summary, explanations } = splitDashboardExplanations(
    bundle as DashboardBundle,
  );

  // Default -> canonical paths (App.tsx imports src/data-summary.json and the
  // flat /data/ sidecars); other versions -> slug-namespaced paths.
  const slug = versionSlug(version.id);
  const summaryPath = isDefault
    ? path.join(srcDir, "data-summary.json")
    : path.join(srcDir, `data-summary.${slug}.json`);
  const sidecarDir = isDefault ? sidecarRoot : path.join(sidecarRoot, slug);

  const source = {
    versionId: version.id,
    artifactSha256: pointer?.sha256 ?? (await sha256Hex(bytes)),
    artifactTag: pointer?.tag ?? null,
    generatedAt: new Date().toISOString(),
  };
  const summaryJson = toAsciiJson(
    Object.assign({ source }, summary, { source }),
  );
  writeFileSync(summaryPath, summaryJson);
  mkdirSync(sidecarDir, { recursive: true });

  const sha256 = (text: string) =>
    createHash("sha256").update(text, "utf8").digest("hex");
  const sidecarSizes: string[] = [];
  for (const texts of Object.values(explanations)) {
    const file = withRewrittenExplanations(
      withNoteErrata(texts, source.artifactTag, noteErrata, sha256),
      source.artifactTag,
      rewritten,
      sha256,
    );
    const sidecarJson = JSON.stringify(file);
    writeFileSync(
      path.join(sidecarDir, `explanations-${file.country}.json`),
      sidecarJson,
    );
    sidecarSizes.push(`${file.country} ${formatMb(sidecarJson.length)}`);
  }

  return (
    `prepare-data: [${version.id}] ${formatMb(bytes.length)} payload from ` +
    `${origin} -> ${formatMb(summaryJson.length)} bundled summary + ` +
    `lazy explanations (${sidecarSizes.join(", ")})`
  );
}

function pruneFiles(dir: string, pattern: RegExp, keep: Set<string>): void {
  // Only unlink regular files in this directory. Never follow a symlink.
  if (!lstatSync(dir, { throwIfNoEntry: false })?.isDirectory()) return;
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isFile() || !pattern.test(entry.name) || keep.has(entry.name)) continue;
    const file = path.join(dir, entry.name);
    unlinkSync(file);
    console.log(`prepare-data: removed ${file}`);
  }
}

const registry = parseDataVersionRegistry(
  JSON.parse(readFileSync(registryPath, "utf8")),
);
prepareServingConfiguration();
const noteErrata: JudgeNoteErrataFile = JSON.parse(
  readFileSync(noteErrataPath, "utf8"),
);
const rewritten: RewrittenExplanationsFile = JSON.parse(
  readFileSync(rewrittenPath, "utf8"),
);

// Build the default first so a local src/data.json export surfaces problems
// before the network fetches for archived versions.
const ordered = [...registry.versions].sort((a, b) =>
  a.id === registry.default ? -1 : b.id === registry.default ? 1 : 0,
);

const cacheFiles = new Set<string>();
const summaries = new Set<string>();
for (const version of ordered) {
  const isDefault = version.id === registry.default;
  const local = isDefault && existsSync(sourcePath);
  // Keep the registered release in cache even when a local export overrides it.
  const pointer = resolvePointer(version, local);
  if (pointer) cacheFiles.add(cacheFilename(pointer));
  if (!isDefault) summaries.add(`data-summary.${versionSlug(version.id)}.json`);

  const line = await buildVersion(version, isDefault, local ? null : pointer);
  console.log(line);
}

pruneFiles(cacheDir, /^dashboard-data-[0-9a-f]{16}\.json$/, cacheFiles);
pruneFiles(srcDir, /^data-summary\.[^.]+\.json$/, summaries);
