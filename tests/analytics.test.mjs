import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import ts from "typescript";

// Test the real TS implementation without installing a separate test runner.
// The only substitutions provide the JSON module and Vite's build-time environment.
const fixture = JSON.parse(
  execFileSync(
    "python3",
    [
      "-c",
      'import json; from scripts.aggregate import build_snapshot; print(json.dumps(build_snapshot("tests/fixtures/requests.csv")))',
    ],
    { encoding: "utf8" },
  ),
);
const source = readFileSync(
  new URL("../src/data/analytics.ts", import.meta.url),
  "utf8",
)
  .replace(
    'import fallbackSummary from "./summary.json";',
    `const fallbackSummary = ${JSON.stringify(fixture.meta)};`,
  )
  .replaceAll("import.meta.env.BASE_URL", '"/atlas/"');
const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const { aggregate, blankFilters, validateSnapshot, loadAnalytics } =
  await import(
    `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
  );
const asMap = (points) =>
  Object.fromEntries(points.map((p) => [p.name, p.count]));

test("full dashboard totals reconcile with the generated synthetic summary", () => {
  const data = aggregate(fixture.rows, blankFilters);
  assert.equal(data.total, 8);
  assert.equal(data.completed, 7);
  assert.equal(data.missing, 1);
  assert.equal(data.valid, 6);
  assert.equal(data.routed, 1);
  for (const [key, metaKey] of [
    ["departments", "departments"],
    ["incidents", "incidents"],
    ["statuses", "statuses"],
    ["channels", "channels"],
  ]) {
    assert.deepEqual(asMap(data[key]), fixture.meta[metaKey]);
    assert.equal(
      data[key].reduce((sum, p) => sum + p.count, 0),
      fixture.meta.records,
    );
  }
  assert.deepEqual(asMap(data.monthly), {
    Jan: 2,
    Feb: 2,
    Mar: 3,
    Apr: 0,
    May: 0,
    Jun: 0,
    Jul: 0,
    Aug: 0,
    Sep: 0,
    Oct: 0,
    Nov: 0,
    Dec: 1,
  });
  assert.deepEqual(
    data.resolution.map((p) => p.count),
    [1, 2, 1, 1, 1],
  );
  assert.equal(
    data.resolution.reduce((sum, p) => sum + p.count, 0),
    fixture.meta.validResolution,
  );
});

test("each filter recalculates underlying counts", () => {
  for (const [key, value, expected] of [
    ["month", "Mar", 3],
    ["department", "A", 4],
    ["incident", "Trash", 4],
    ["status", "Routed", 1],
  ]) {
    const data = aggregate(fixture.rows, { ...blankFilters, [key]: value });
    assert.equal(data.total, expected);
    for (const chart of [
      "monthly",
      "departments",
      "incidents",
      "statuses",
      "channels",
    ]) {
      assert.equal(
        data[chart].reduce((sum, p) => sum + p.count, 0),
        expected,
      );
    }
  }
});

test("combined filters retain duplicates and valid zero-duration intervals", () => {
  const data = aggregate(fixture.rows, {
    month: "Jan",
    department: "A",
    incident: "Leak",
    status: "Service Completed",
  });
  assert.equal(data.total, 2);
  assert.equal(data.completed, 2);
  assert.equal(data.valid, 2);
  assert.equal(data.missing, 0);
  assert.deepEqual(
    data.resolution.map((p) => p.count),
    [1, 1, 0, 0, 0],
  );
  assert.deepEqual(data.monthly, [{ name: "Jan", count: 2 }]);
});

test("status filtering excludes other statuses from missing-closure counts", () => {
  assert.equal(
    aggregate(fixture.rows, { ...blankFilters, status: "Service Completed" })
      .missing,
    0,
  );
  assert.equal(
    aggregate(fixture.rows, { ...blankFilters, status: "Routed" }).missing,
    1,
  );
});

test("empty inputs and impossible combinations produce zero metrics", () => {
  for (const data of [
    aggregate([], blankFilters),
    aggregate(fixture.rows, {
      ...blankFilters,
      department: "A",
      incident: "Trash",
    }),
  ]) {
    for (const key of ["total", "completed", "missing", "valid", "routed"])
      assert.equal(data[key], 0);
    assert.ok(data.monthly.every((p) => p.count === 0));
    assert.ok(data.resolution.every((p) => p.count === 0));
    assert.deepEqual(data.departments, []);
  }
});

test("resetting filters restores totals without modifying input", () => {
  const original = JSON.stringify(fixture.rows);
  aggregate(fixture.rows, { ...blankFilters, status: "Routed" });
  assert.equal(aggregate(fixture.rows, blankFilters).total, 8);
  assert.equal(JSON.stringify(fixture.rows), original);
});

test("snapshot validation rejects stale metadata and malformed rows", () => {
  const id = fixture.meta.snapshotId;
  assert.deepEqual(validateSnapshot(fixture, id), fixture.rows);
  for (const value of [null, {}, { ...fixture, meta: { snapshotId: "old" } }]) {
    assert.throws(() => validateSnapshot(value, id), /version mismatch/);
  }
  for (const rows of [
    null,
    [["Jan"]],
    [[...fixture.rows[0].slice(0, 14), -1]],
    [[...fixture.rows[0].slice(0, 14), "1"]],
  ]) {
    assert.throws(
      () => validateSnapshot({ ...fixture, rows }, id),
      /Invalid analytics snapshot rows/,
    );
  }
});

test("loader requests the matching version and rejects stale or missing responses", async (t) => {
  const calls = [];
  let response = { ok: true, json: async () => fixture };
  t.mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return response;
  });
  const controller = new AbortController();
  assert.deepEqual(await loadAnalytics(controller.signal), fixture.rows);
  assert.equal(
    calls[0].url,
    `/atlas/data/snapshots/${fixture.meta.snapshotId}.json`,
  );
  assert.equal(calls[0].options.signal, controller.signal);
  response = {
    ok: true,
    json: async () => ({ ...fixture, meta: { snapshotId: "stale" } }),
  };
  await assert.rejects(loadAnalytics(controller.signal), /version mismatch/);
  response = { ok: false };
  await assert.rejects(loadAnalytics(controller.signal), /could not be loaded/);
});

test("shipped summary, compatibility alias and version agree", () => {
  const summary = JSON.parse(
    readFileSync(new URL("../src/data/summary.json", import.meta.url), "utf8"),
  );
  const alias = JSON.parse(
    readFileSync(
      new URL("../public/data/analytics.json", import.meta.url),
      "utf8",
    ),
  );
  const version = JSON.parse(
    readFileSync(
      new URL(
        `../public/data/snapshots/${summary.snapshotId}.json`,
        import.meta.url,
      ),
      "utf8",
    ),
  );
  assert.deepEqual(alias, version);
  assert.deepEqual(summary, version.meta);
  const data = aggregate(version.rows, blankFilters);
  assert.equal(data.total, summary.records);
  assert.equal(data.missing, summary.missingClosure);
  assert.equal(data.valid, summary.validResolution);
  assert.deepEqual(data.medianResolution, {
    medianHours: summary.medianHours,
    sampleCount: summary.validResolution,
  });
  assert.equal(data.completed, summary.statuses["Service Completed"]);
  for (const key of ["departments", "incidents", "statuses", "channels"])
    assert.deepEqual(asMap(data[key]), summary[key]);
  assert.deepEqual(asMap(data.monthly), summary.months);
  assert.equal(
    data.resolution.reduce((sum, p) => sum + p.count, 0),
    summary.validResolution,
  );
});

test("selected median uses exact record intervals for odd and even sample sizes", () => {
  assert.deepEqual(
    aggregate(fixture.rows, { ...blankFilters, department: "A" })
      .medianResolution,
    { medianHours: 24, sampleCount: 3 },
  );
  assert.deepEqual(aggregate(fixture.rows, blankFilters).medianResolution, {
    medianHours: 48,
    sampleCount: 6,
  });
  assert.deepEqual(
    aggregate(fixture.rows, { ...blankFilters, department: "B" })
      .medianResolution,
    { medianHours: 72, sampleCount: 3 },
  );
});

test("median changes with each relevant filter and their intersection", () => {
  for (const [filters, medianHours, sampleCount] of [
    [{ month: "Jan" }, 12, 2],
    [{ month: "Feb" }, 120, 2],
    [{ incident: "Leak" }, 24, 3],
    [{ status: "Routed" }, null, 0],
    [
      {
        month: "Mar",
        department: "A",
        incident: "Leak",
        status: "Service Completed",
      },
      720,
      1,
    ],
  ]) {
    const data = aggregate(fixture.rows, { ...blankFilters, ...filters });
    assert.deepEqual(data.medianResolution, { medianHours, sampleCount });
    assert.equal(data.medianResolution.sampleCount, data.valid);
  }
});

test("missing, negative-only, and empty selections have no median rather than zero", () => {
  for (const filters of [
    { status: "Routed" },
    { month: "Mar", department: "B" },
    { department: "A", incident: "Trash" },
  ]) {
    assert.deepEqual(
      aggregate(fixture.rows, { ...blankFilters, ...filters }).medianResolution,
      { medianHours: null, sampleCount: 0 },
    );
  }
  assert.deepEqual(aggregate([], blankFilters).medianResolution, {
    medianHours: null,
    sampleCount: 0,
  });
});

test("zero and fractional durations are not discarded or rounded before calculating", () => {
  const row = [...fixture.rows[0]];
  row[5] = 1;
  row[8] = 1;
  row[9] = 1;
  row[10] = 0;
  row[15] = [0];
  assert.deepEqual(aggregate([row], blankFilters).medianResolution, {
    medianHours: 0,
    sampleCount: 1,
  });
  row[5] = 2;
  row[8] = 2;
  row[9] = 2;
  row[15] = [0.123456789, 0.987654321];
  assert.deepEqual(aggregate([row], blankFilters).medianResolution, {
    medianHours: (0.123456789 + 0.987654321) / 2,
    sampleCount: 2,
  });
});

test("unequal groups use pooled records, not medians of groups or histogram estimates", () => {
  const first = [...fixture.rows[0]];
  first[5] = 3;
  first[8] = 3;
  first[9] = 3;
  first[10] = 0;
  first[15] = [2, 0, 1];
  const second = [...fixture.rows[1]];
  second[5] = 1;
  second[8] = 1;
  second[15] = [100];
  const before = JSON.stringify([first, second]);
  assert.deepEqual(aggregate([first, second], blankFilters).medianResolution, {
    medianHours: 1.5,
    sampleCount: 4,
  });
  assert.equal(JSON.stringify([first, second]), before);
});

test("snapshot validator rejects absent, negative, nonfinite or miscounted duration samples", () => {
  for (const samples of [
    undefined,
    [-1, 24],
    [NaN, 24],
    [Infinity, 24],
    [0],
    ["0", 24],
  ]) {
    const row = [...fixture.rows[0]];
    row[15] = samples;
    assert.throws(
      () =>
        validateSnapshot({ ...fixture, rows: [row] }, fixture.meta.snapshotId),
      /Invalid analytics snapshot rows/,
    );
  }
});
