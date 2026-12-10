import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
const summary = JSON.parse(
  readFileSync(new URL("../src/data/summary.json", import.meta.url), "utf8"),
);
let code = readFileSync(
  new URL("../src/services/assistant.ts", import.meta.url),
  "utf8",
)
  .replace(
    'import { findings } from "../data/analytics";',
    `const findings=${JSON.stringify(summary)};`,
  )
  .replaceAll("import.meta.env.VITE_API_BASE_URL", '"/api"');
const compiled = ts.transpileModule(code, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const { askAssistant, getAssistantHealth, validateAssistantResponse } =
  await import(
    `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
  );
globalThis.window = { setTimeout, clearTimeout };
const response = {
  answer: "Records: 8",
  source: "test.csv",
  mode: "mock",
  supported: true,
  sampleCount: 8,
  evidence: [
    {
      kind: "calculation",
      source: "snapshot:test",
      detail: "SUM(record_count)",
    },
  ],
  caveats: ["Record counts, not unique cases."],
  filters: {
    month: null,
    department: null,
    incident: null,
    status: null,
    channel: null,
  },
  results: [{ label: "Records", value: 8 }],
  snapshotId: summary.snapshotId,
};

test("assistant posts typed bounded history and matching snapshot with no credential", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    calls.push({ url, options });
    return { ok: true, json: async () => response };
  });
  const result = await askAssistant({
    question: "Count records",
    history: Array.from({ length: 20 }, () => ({
      role: "user",
      text: "x".repeat(2100),
      source: "ignored",
      mode: "mock",
    })),
  });
  assert.deepEqual(result, response);
  const body = JSON.parse(calls[0].options.body);
  assert.equal(calls[0].url, "/api/assistant");
  assert.equal(body.history.length, 12);
  assert.equal(body.history[0].text.length, 2000);
  assert.deepEqual(Object.keys(body.history[0]), ["role", "text"]);
  assert.equal(body.snapshotId, summary.snapshotId);
  assert.deepEqual(calls[0].options.headers, {
    "Content-Type": "application/json",
  });
});

test("backend mode is checked rather than inferred from a configured URL", async (t) => {
  t.mock.method(globalThis, "fetch", async () => ({
    ok: true,
    json: async () => ({
      status: "ok",
      mode: "mock",
      snapshotId: summary.snapshotId,
    }),
  }));
  assert.equal((await getAssistantHealth()).mode, "mock");
});

test("assistant response validator rejects missing evidence, bad modes and mixed snapshots", () => {
  for (const value of [
    { ...response, evidence: undefined },
    { ...response, mode: "live" },
    { ...response, sampleCount: -1 },
    { ...response, results: [{ label: "x", value: NaN }] },
  ])
    assert.throws(() => validateAssistantResponse(value), /invalid response/);
  assert.throws(
    () => validateAssistantResponse({ ...response, snapshotId: "old" }),
    /snapshots differ/,
  );
});

test("HTTP failures never fall back to prepared answers", async (t) => {
  for (const status of [409, 413, 422, 429, 500, 502, 504]) {
    const mock = t.mock.method(globalThis, "fetch", async () => ({
      ok: false,
      status,
    }));
    await assert.rejects(
      askAssistant({ question: "Count records", history: [] }),
    );
    mock.mock.restore();
  }
});

test("network failure and timeout are explicit", async (t) => {
  const mock = t.mock.method(globalThis, "fetch", async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(
    askAssistant({ question: "Count records", history: [] }),
    /Cannot reach/,
  );
  mock.mock.restore();
  t.mock.method(globalThis, "fetch", async () => {
    throw new DOMException("timeout", "AbortError");
  });
  await assert.rejects(
    askAssistant({ question: "Count records", history: [] }),
    /timed out/,
  );
});
