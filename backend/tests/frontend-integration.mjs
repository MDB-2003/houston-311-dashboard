// Real HTTP test: actual frontend service -> loopback FastAPI -> mock planner -> snapshot.
import { before, after, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import ts from "typescript";
let server,
  service,
  logs = "";
before(async () => {
  server = spawn(
    "backend/.venv/bin/python",
    [
      "-m",
      "uvicorn",
      "backend.app.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      "0",
    ],
    {
      env: {
        ...process.env,
        ASSISTANT_PROVIDER: "mock",
        OPENAI_API_KEY: "",
        OPENAI_MODEL: "",
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  const url = await new Promise((resolve, reject) => {
    const timer = setTimeout(
      () => reject(new Error(`Backend startup timed out: ${logs}`)),
      15000,
    );
    const collect = (chunk) => {
      logs += chunk;
      const match = logs.match(
        /Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/,
      );
      if (match) {
        clearTimeout(timer);
        resolve(match[1]);
      }
    };
    server.stdout.on("data", collect);
    server.stderr.on("data", collect);
    server.on("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    server.on("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`Backend exited ${code}: ${logs}`));
    });
  });
  const summary = JSON.parse(readFileSync("src/data/summary.json", "utf8"));
  let source = readFileSync("src/services/assistant.ts", "utf8")
    .replace(
      'import { findings } from "../data/analytics";',
      `const findings=${JSON.stringify(summary)};`,
    )
    .replaceAll("import.meta.env.VITE_API_BASE_URL", JSON.stringify(url));
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2020,
    },
  }).outputText;
  service = await import(
    `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
  );
  globalThis.window = { setTimeout, clearTimeout };
});
after(async () => {
  if (server && server.exitCode === null) {
    server.kill("SIGTERM");
    await new Promise((resolve) => server.once("exit", resolve));
  }
});
test("frontend health and numeric evidence cross real HTTP in mock mode", async () => {
  assert.equal((await service.getAssistantHealth()).mode, "mock");
  const answer = await service.askAssistant({
    question:
      "Count Water Leak records for Public Works in June with status Service Completed",
    history: [],
  });
  assert.equal(answer.mode, "mock");
  assert.equal(answer.results[0].value, 2141);
  assert.equal(answer.sampleCount, 2141);
  assert.equal(answer.evidence[0].kind, "calculation");
});
test("frontend receives retrieved methodology and explicit unsupported responses", async () => {
  const result = await service.askAssistant({
    question: "Explain missing closure dates and SLA limitations",
    history: [],
  });
  assert.ok(result.evidence.some((e) => e.kind === "document"));
  assert.match(result.answer, /not proof/);
  const unsupported = await service.askAssistant({
    question: "Forecast next year",
    history: [],
  });
  assert.equal(unsupported.supported, false);
  assert.deepEqual(unsupported.results, []);
});
