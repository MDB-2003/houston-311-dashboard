# Assistant acceptance audit — 2026-10-22

Result: the tested, documented mock-mode flow passes. No application-code fixes were required. This report is the only intentional source-file addition; the production build was regenerated. No metrics, snapshots, UI design, or features were changed.

## Environment and method

- Started the existing installed environment with the documented Uvicorn entry point on `127.0.0.1:8000` and Vite on `127.0.0.1:5173`. Explicitly set `ASSISTANT_PROVIDER=mock`, `OPENAI_API_KEY=`, and `OPENAI_MODEL=` to prevent inherited credentials/provider settings from affecting the audit. A clean dependency installation was not repeated.
- Submitted questions using the real React form in Chromium through the Playwright skill. Captured the `/api/assistant` responses crossing the Vite proxy to FastAPI, and checked rendered answers, scope, sample counts, badges, expanded evidence, and caveats.
- Independently read every cleaned CSV row with Python's CSV reader, counted months/incidents and the selected cohort, and computed its median from valid timestamp differences. No production aggregation function was used for this independent check. The CSV SHA-256 matched the bundled summary; all twelve monthly totals and all incident totals also matched.
- Snapshot: `cfe3e61a19e0df1bb56d186d43a8d6478f6a3d962f484bf4231b9da0c31f698f`.
- Browser checks were executable assertions against rendered controls/text and network responses, not an exhaustive visual, accessibility, or cross-browser audit.

## Acceptance scenarios

| Scenario | Status | Verification and observed result |
| --- | --- | --- |
| Documented local startup and React → FastAPI → React | PASS | Browser; health reported mock, form submissions returned real HTTP 200 responses and rendered answers. Existing installed dependencies used. |
| June monthly count | PASS | Browser + independent CSV: 45,538 records, sample count 45,538, scope Jun. |
| November monthly count | PASS | Browser + independent CSV: 28,623 records, sample count 28,623, scope Nov. |
| Incident ranking | PASS | Browser + independent CSV: Missed Garbage Pickup 39,289; Water Leak 38,308; Missed Recycling Pickup 34,226. Sample denominator 445,475 includes groups outside the top three, as the evidence explains. |
| Direct incident comparison limitation | PASS | Browser: “Compare Water Leak and Missed Garbage Pickup” returned `supported:false`, no results/sample count, and guidance to ask a supported ranking/count question. Direct pairwise comparisons are not implemented; this passes limitation handling, not comparison functionality. |
| Combined filtered count | PASS | Browser + independent CSV: “Count Water Leak records for Public Works in June with status Service Completed” returned 2,141 with all four filters in the response. |
| Combined filtered exact median | PASS | Browser + independent CSV: same scope returned 25.338055555555556 hours with 2,141 valid intervals. Answer displayed 25.338056, matching its documented six-decimal formatting. |
| Dashboard reconciliation with active filters | PASS | Browser: selected Jun / Public Works / Water Leak / Service Completed; dashboard showed 2,141 records, 25.3 h, and 2,141 valid intervals. Matches assistant and CSV with documented display rounding. |
| No implicit scope inheritance | PASS | Browser: after visiting the filtered dashboard, “Count records” returned all 445,475 records. The assistant explicitly states dashboard selections and earlier messages are not implicitly applied. Explicit filters in a complete question are required. |
| Empty valid-resolution sample | PASS | Browser: median for Public Works with Missed Garbage Pickup returned “No valid resolution data matches the requested filters,” sample count 0, no numerical result, and calculation evidence. |
| Missing-closure / SLA methodology | PASS | Browser + source inspection: retrieved the data-definitions passage explaining an empty closure date is not proof of open/overdue work and routed review candidates are not confirmed SLA violations. Additional passages covered observation window and scope limitations. Source names and excerpt hashes appeared in expanded evidence. |
| Resolution methodology | PASS | Browser + source inspection: retrieved the actual definition, zero/missing/negative interval rules, exact record-level median, denominator, and naive timestamp limitations from data definitions and README. No numerical sample count was fabricated. |
| Unsupported forecast | PASS | Browser: “Forecast 2027 demand” returned an explicit limitation, `supported:false`, empty results/evidence, and no sample count. |
| Samples, caveats, evidence and mock labels | PASS | Browser assertions for ten representative submissions checked rendered answer, applicable denominator, each caveat, per-answer mock badge, and expanded evidence content. Header identified mock mode/no live AI. |
| Loading state and duplicate-submit controls | PASS | Browser with an injected one-second network delay followed by the real backend: “Preparing your answer…” visible; input and Send disabled; real answer appeared on completion. |
| Invalid requests and snapshot mismatch | PASS | Real HTTP through Vite, driven by browser request API (not form input): missing/blank question, extra SQL field, and malformed JSON returned 422; mismatched snapshot returned 409; body over 32 KiB returned 413. Backend automated tests also cover request limits. |
| Sanitized provider error and retry | PASS | Browser with injected HTTP 502 containing a private-error sentinel: UI displayed its fixed provider-failed message, not response detail. Removing interception and clicking Retry returned real June count 45,538. Backend automated fault-injection tests separately verified 500/502/504 exceptions do not disclose their secret sentinel. |
| Actual backend unavailability | PASS | Stopped Uvicorn, reloaded browser, and submitted: unavailable header and HTTP 500 proxy-error guidance appeared, with no fallback answer. Restarted mock backend; Retry returned 445,475, removed the alert, and restored the mock header. |
| Credential exposure in audited paths | PASS | No key supplied. Browser request had no Authorization header or API-key field. Scans of `src` and built `dist/assets` found no `OPENAI_API_KEY`, key-shaped token, or Bearer-credential pattern. Reviewed browser console and server output: only expected resource errors/access logs, no credentials. Environment examples contain placeholders; backend `.env` patterns are ignored. This is scoped inspection, not proof about every possible external deployment/log configuration. |
| Frontend/pipeline tests | PASS | `npm test`: 14 Python aggregation tests + 20 Node analytics/client tests. |
| Backend tests | PASS | `npm run test:backend`: 16 tests, including numerical evidence, retrieval, unsupported questions, validation, sanitized exceptions, and fake OpenAI transport. |
| Real HTTP integration tests | PASS | `npm run test:integration`: 2 tests using the actual TypeScript service and a temporary mock FastAPI server. |
| TypeScript | PASS | `npm run typecheck`. |
| Production build | PASS | `npm run build`; TypeScript build and Vite bundling succeeded. Production reverse-proxy deployment was not exercised. |
| Live OpenAI behavior | NOT TESTED | Intentionally no live calls or real API key. Only the existing fake-transport tests exercised the OpenAI adapter. |
| Production hosting, authentication, cross-browser/mobile coverage | NOT TESTED | Outside this local assistant acceptance run. No claim of production deployment readiness. |

## Failures and limitations

No application failures were discovered in these scenarios, so no application changes were made. Two browser harness assertions initially failed: CSS uppercase rendering affected a case-sensitive `innerText` badge check, and accumulated chat history produced duplicate text matches. Rechecking DOM text and clearing the test conversation resolved those harness issues; they were not product defects.

All 52 automated tests passed. Browser scenarios above are separate acceptance checks, not additional tests counted in that total. Expected console HTTP errors occurred only during injected 502 responses and the deliberately stopped-backend test.

The assistant remains a bounded mock query interpreter by default. It supports rankings rather than direct pairwise comparisons, uses explicit question filters rather than dashboard state, and retrieves extractive documentation rather than generating a freeform synthesis. Public production authentication and deployment remain untested. Temporary audit servers and browser were stopped after verification.
