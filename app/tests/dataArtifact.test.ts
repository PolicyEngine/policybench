import { describe, expect, test } from "bun:test";

import {
  assertDashboardShape,
  parseArtifactPointer,
  sha256Hex,
} from "../src/lib/dataArtifact";
import missingPredictions from "./fixtures/dashboard-missing-predictions.json";
import unknownSchema from "./fixtures/dashboard-unknown-schema.json";

const VALID_POINTER = {
  version: 1,
  repo: "PolicyEngine/policybench",
  tag: "dashboard-data-20260610",
  asset: "dashboard-data.json",
  url: "https://github.com/PolicyEngine/policybench/releases/download/dashboard-data-20260610/dashboard-data.json",
  sha256: "a".repeat(64),
  bytes: 57_000_000,
};

const VALID_COUNTRY = {
  ...missingPredictions.countries.us,
  scenarioPredictions: {},
};
const VALID_PAYLOAD = { countries: { us: VALID_COUNTRY } };

describe("parseArtifactPointer", () => {
  test("accepts a valid pointer", () => {
    expect(parseArtifactPointer(VALID_POINTER)).toEqual(VALID_POINTER);
  });

  test.each([
    [{ ...VALID_POINTER, version: 2 }, /version/],
    [{ ...VALID_POINTER, sha256: "xyz" }, /sha256/],
    [{ ...VALID_POINTER, url: "http://insecure.example/x" }, /https/],
    [{ ...VALID_POINTER, bytes: "big" }, /bytes/],
    [{ ...VALID_POINTER, tag: "" }, /tag/],
    [null, /object/],
  ])("rejects %j", (pointer, message) => {
    expect(() => parseArtifactPointer(pointer)).toThrow(message);
  });
});

describe("sha256Hex", () => {
  test("matches a known vector", async () => {
    // sha256("abc")
    expect(await sha256Hex(new TextEncoder().encode("abc"))).toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
  });
});

describe("assertDashboardShape", () => {
  test("accepts the combined payload with an empty predictions object", () => {
    expect(() => assertDashboardShape(VALID_PAYLOAD, "data.json")).not.toThrow();
  });

  test("accepts dashboard schema version 1", () => {
    const payload = { ...VALID_PAYLOAD, schemaVersion: 1 };
    expect(() => assertDashboardShape(payload, "data.json")).not.toThrow();
  });

  test.each([unknownSchema.schemaVersion, "1", null])("rejects dashboard schema version %j", (schemaVersion) => {
    const payload = { ...VALID_PAYLOAD, schemaVersion };
    expect(() => assertDashboardShape(payload, "data.json")).toThrow(
      `unsupported dashboard schema version ${JSON.stringify(schemaVersion)}`,
    );
  });

  test("rejects a missing predictions section", () => {
    expect(() => assertDashboardShape(missingPredictions, "data.json")).toThrow(
      /countries\.us.*scenarioPredictions/,
    );
  });

  test.each([[null], [[]], [1]])("rejects non-object predictions: %j", (scenarioPredictions) => {
    const us = { ...VALID_COUNTRY, scenarioPredictions };
    expect(() => assertDashboardShape({ countries: { us } }, "data.json")).toThrow(
      /countries\.us\.scenarioPredictions must be an object/,
    );
  });

  test.each(Object.keys(missingPredictions.countries.us))("requires country key %s", (section) => {
    const us = { ...VALID_COUNTRY };
    Reflect.deleteProperty(us, section);
    expect(() => assertDashboardShape({ countries: { us } }, "data.json")).toThrow(
      `countries.us: missing required keys: ${section}`,
    );
  });

  test("names the per-country mistake specifically", () => {
    expect(() =>
      assertDashboardShape(
        { country: "us", modelStats: [], scenarios: {} },
        "data.json",
      ),
    ).toThrow(/per-country export/);
  });

  test("rejects payloads without countries", () => {
    expect(() => assertDashboardShape({ foo: 1 }, "data.json")).toThrow(
      /missing top-level "countries"/,
    );
    expect(() => assertDashboardShape({ countries: {} }, "data.json")).toThrow(
      /non-empty/,
    );
  });
});
