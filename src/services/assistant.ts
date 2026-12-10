import { findings } from "../data/analytics";
import type {
  AssistantRequest,
  AssistantResponse,
  AssistantHealth,
} from "../types";

// Only a public origin is configurable in the browser; credentials stay in FastAPI.
const baseUrl = (import.meta.env.VITE_API_BASE_URL?.trim() || "/api").replace(
  /\/$/,
  "",
);
function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
function mode(value: unknown) {
  return value === "mock" || value === "openai";
}
export function validateAssistantResponse(value: unknown): AssistantResponse {
  if (
    !object(value) ||
    typeof value.answer !== "string" ||
    typeof value.source !== "string" ||
    !mode(value.mode) ||
    typeof value.supported !== "boolean" ||
    !(
      value.sampleCount === null ||
      (typeof value.sampleCount === "number" &&
        Number.isSafeInteger(value.sampleCount) &&
        value.sampleCount >= 0)
    ) ||
    !Array.isArray(value.evidence) ||
    !value.evidence.every(
      (e) =>
        object(e) &&
        (e.kind === "calculation" || e.kind === "document") &&
        typeof e.source === "string" &&
        typeof e.detail === "string",
    ) ||
    !Array.isArray(value.caveats) ||
    !value.caveats.every((c) => typeof c === "string") ||
    !object(value.filters) ||
    !["month", "department", "incident", "status", "channel"].every(
      (k) =>
        value.filters &&
        object(value.filters) &&
        (value.filters[k] === null || typeof value.filters[k] === "string"),
    ) ||
    !Array.isArray(value.results) ||
    !value.results.every(
      (r) =>
        object(r) &&
        typeof r.label === "string" &&
        typeof r.value === "number" &&
        Number.isFinite(r.value),
    ) ||
    typeof value.snapshotId !== "string"
  )
    throw new Error("The assistant returned an invalid response.");
  if (value.snapshotId !== findings.snapshotId)
    throw new Error(
      "Frontend and backend snapshots differ. Restart with matching data.",
    );
  return value as unknown as AssistantResponse;
}
async function requestJson(path: string, body?: unknown): Promise<unknown> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 25000);
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method: body === undefined ? "GET" : "POST",
      ...(body === undefined
        ? {}
        : {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const messages: Record<number, string> = {
        409: "Frontend and backend snapshots differ. Restart with matching data.",
        413: "The conversation is too large. Clear it and try a shorter question.",
        422: "The question or history is invalid. Try a shorter, complete question.",
        429: "The assistant is busy or rate limited. Try again shortly.",
        502: "The assistant provider failed. Please retry or check the backend configuration.",
        504: "The assistant provider timed out. Please retry.",
      };
      throw new Error(
        messages[response.status] ||
          `Assistant backend error (${response.status}). Check that FastAPI is running.`,
      );
    }
    return await response.json();
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw new Error("The assistant timed out. Please retry.");
    if (error instanceof TypeError)
      throw new Error(
        "Cannot reach the assistant backend. Start FastAPI and check the API URL.",
      );
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }
}
export async function getAssistantHealth(): Promise<AssistantHealth> {
  const value = await requestJson("/health");
  if (
    !object(value) ||
    value.status !== "ok" ||
    !mode(value.mode) ||
    value.snapshotId !== findings.snapshotId
  )
    throw new Error("Backend health or snapshot version is invalid.");
  return value as unknown as AssistantHealth;
}
export async function askAssistant(
  request: AssistantRequest,
): Promise<AssistantResponse> {
  // UI evidence is not sent back as trusted context; cap history at the wire boundary.
  const history = request.history
    .slice(-12)
    .map(({ role, text }) => ({ role, text: text.slice(0, 2000) }));
  return validateAssistantResponse(
    await requestJson("/assistant", {
      question: request.question,
      history,
      snapshotId: findings.snapshotId,
    }),
  );
}
