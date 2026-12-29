/**
 * What the methodology copy says about the engine behind excluded outputs.
 * An excluded output keeps the value its exclusion was decided on, computed
 * with the engine version its record names (the payload's
 * referenceExclusions[].engineVersion), which can be older than the engine
 * behind the scored references.
 */
import type { ReferenceExclusion } from "../types";

function compareVersions(a: string, b: string): number {
  const left = a.split(".").map(Number);
  const right = b.split(".").map(Number);
  for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
    const diff = (left[i] ?? 0) - (right[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

/** Excluded outputs counted by the policyengine-us version of their value,
 * oldest version first. */
export function excludedOutputsByEngine(
  exclusions: ReferenceExclusion[],
): Array<[string, number]> {
  const counts = new Map<string, number>();
  for (const exclusion of exclusions) {
    const version = exclusion.engineVersion.replace(/^policyengine-us /, "");
    counts.set(version, (counts.get(version) ?? 0) + 1);
  }
  return [...counts.entries()].sort(([a], [b]) => compareVersions(a, b));
}

/**
 * "The 56 excluded outputs keep the values they were decided on (52 computed
 * with policyengine-us 1.755.4, 4 with 2.15.17), even where 2.60.0 gives a
 * different one." Null where nothing is excluded.
 */
export function excludedOutputEngineSentence(
  exclusions: ReferenceExclusion[] | undefined,
  referenceEngineVersion: string | null,
): string | null {
  if (!exclusions || exclusions.length === 0) return null;
  const engines = excludedOutputsByEngine(exclusions);
  // A value the reference engine itself gave is the one it gives now.
  const newerEngine =
    referenceEngineVersion !== null &&
    engines.some(([version]) => version !== referenceEngineVersion);
  if (exclusions.length === 1) {
    return (
      `The one excluded output keeps the value it was decided on (computed with policyengine-us ${engines[0][0]})` +
      `${newerEngine ? `, even if ${referenceEngineVersion} gives a different one` : ""}.`
    );
  }
  const groups = engines.map(([version, count], index) =>
    index === 0
      ? `${count.toLocaleString("en-US")} computed with policyengine-us ${version}`
      : `${count.toLocaleString("en-US")} with ${version}`,
  );
  return (
    `The ${exclusions.length.toLocaleString("en-US")} excluded outputs keep the values they were decided on (${groups.join(", ")})` +
    `${newerEngine ? `, even where ${referenceEngineVersion} gives a different one` : ""}.`
  );
}
