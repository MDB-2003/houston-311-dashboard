import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Bot, Send, Trash2 } from "lucide-react";
import { askAssistant, getAssistantHealth } from "../services/assistant";
import { findings, number } from "../data/analytics";
import type { Message, AssistantMode } from "../types";
function ChatMessage({ message }: { message: Message }) {
  return (
    <article className={`message ${message.role}`}>
      <div className="message-avatar">
        {message.role === "assistant" ? <Bot size={18} /> : "Y"}
      </div>
      <div>
        <div className="message-role">
          {message.role === "assistant" ? "H311" : "You"}
          {message.mode && (
            <span className="badge">
              {message.mode === "mock"
                ? "Mock provider · no live AI"
                : "OpenAI query planner · backend evidence"}
            </span>
          )}
        </div>
        <p>{message.text}</p>
        {message.source && <small>{message.source}</small>}
        {message.sampleCount !== undefined && message.sampleCount !== null && (
          <small>Relevant sample count: {number(message.sampleCount)}</small>
        )}
        {message.filters &&
          message.evidence?.some((e) => e.kind === "calculation") && (
            <small>
              Scope:{" "}
              {Object.values(message.filters).filter(Boolean).join(" / ") ||
                "All 2025 records"}
            </small>
          )}
        {message.evidence && message.evidence.length > 0 && (
          <details className="data-table">
            <summary>Calculation and evidence</summary>
            {message.evidence.map((e, i) => (
              <div key={i}>
                <strong>{e.source}</strong>
                <p>{e.detail}</p>
              </div>
            ))}
          </details>
        )}
        {message.caveats?.map((c, i) => (
          <small key={i}>{c}</small>
        ))}
      </div>
    </article>
  );
}
export default function Assistant() {
  const [backendMode, setBackendMode] = useState<AssistantMode | null>(null);
  const [healthFailed, setHealthFailed] = useState(false);
  useEffect(() => {
    let active = true;
    getAssistantHealth()
      .then((h) => {
        if (active) setBackendMode(h.mode);
      })
      .catch(() => {
        if (active) setHealthFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);
  const [messages, setMessages] = useState<Message[]>([]);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const lock = useRef(false);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages, busy, error]);
  async function ask(text: string, retry = false) {
    if (!text.trim() || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    setFailed(text);
    const history = retry ? messages.slice(0, -1) : messages;
    if (!retry) setMessages((prev) => [...prev, { role: "user", text }]);
    setQuery("");
    try {
      const response = await askAssistant({ question: text, history });
      setBackendMode(response.mode);
      setHealthFailed(false);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: response.answer,
          source: response.source,
          mode: response.mode,
          evidence: response.evidence,
          sampleCount: response.sampleCount,
          caveats: response.caveats,
          filters: response.filters,
        },
      ]);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Unable to reach the assistant. Please retry.",
      );
    } finally {
      setBusy(false);
      lock.current = false;
    }
  }
  return (
    <>
      <div className="page-heading">
        <div className="eyebrow">DATA ASSISTANT</div>
        <h1>Ask about the findings</h1>
        <p>
          Ask about record counts, rankings, resolution time, or methodology.
          Include any month, department, incident, or status in your question.
        </p>
      </div>
      <div className="chat-layout">
        <section className="chat-panel">
          <header className="chat-header">
            <Bot size={21} />
            <div>
              <strong>H311 assistant</strong>
              <p>
                {backendMode === "mock"
                  ? "Mock provider active · deterministic queries · no live AI"
                  : backendMode === "openai"
                    ? "OpenAI query planning · verified backend calculations"
                    : healthFailed
                      ? "Backend unavailable · start FastAPI to ask questions"
                      : "Checking backend…"}
              </p>
            </div>
            <button
              className="icon-button"
              aria-label="Clear conversation"
              disabled={busy || !messages.length}
              onClick={() => {
                setMessages([]);
                setError("");
              }}
            >
              <Trash2 size={18} />
            </button>
          </header>
          <div
            className="chat-messages"
            role="log"
            aria-live="polite"
            aria-label="Conversation"
          >
            {!messages.length && (
              <div className="chat-welcome">
                <div className="assistant-symbol">
                  <Bot size={32} />
                </div>
                <h2>What would you like to understand?</h2>
                <p>
                  Try a question about service demand, resolution times, or the
                  limits of the data.
                </p>
              </div>
            )}
            {messages.map((message, i) => (
              <ChatMessage key={i} message={message} />
            ))}
            {busy && (
              <p role="status" className="loading">
                Preparing your answer…
              </p>
            )}
            {error && (
              <div role="alert" className="callout">
                <p>{error}</p>
                <button
                  className="secondary-button"
                  onClick={() => ask(failed, true)}
                >
                  Retry question
                </button>
              </div>
            )}
            <div ref={end} />
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(query);
            }}
            className="chat-form"
          >
            <label htmlFor="question" className="sr-only">
              Your question
            </label>
            <input
              id="question"
              maxLength={2000}
              placeholder="Ask about Houston 311…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              disabled={busy}
            />
            <button
              className="primary-button"
              disabled={busy || !query.trim()}
              aria-label="Send question"
            >
              <Send size={18} />
            </button>
          </form>
          <p className="chat-disclaimer">
            {backendMode === "mock"
              ? "Mock mode makes no model calls. Answers use backend calculations or retrieved documentation."
              : "Review calculation evidence and scope. Unsupported questions receive no invented result."}
          </p>
        </section>
        <aside className="chat-side">
          <div className="eyebrow">SOURCE CONTEXT</div>
          <h2>Houston 311</h2>
          <p>Service requests created in 2025, cleaned for analysis.</p>
          <dl>
            <div>
              <dt>Records</dt>
              <dd>{number(findings.records)}</dd>
            </div>
            {"columns" in findings && (
              <div>
                <dt>Columns</dt>
                <dd>{String(findings.columns)}</dd>
              </div>
            )}
            <div>
              <dt>Coverage</dt>
              <dd>Jan–Dec 2025</dd>
            </div>
            <div>
              <dt>Data mode</dt>
              <dd>CSV snapshot</dd>
            </div>
          </dl>
          <div className="callout">
            Scope comes from your complete question. Dashboard filters and
            earlier messages are not implicitly applied.
          </div>
          <p>
            Missing closure dates don’t prove open work. Repeat case numbers are
            retained. Some closures extend into 2026.
          </p>
          <a href="#dashboard" className="text-button">
            Explore the dashboard <ArrowUpRight size={16} />
          </a>
        </aside>
      </div>
    </>
  );
}
