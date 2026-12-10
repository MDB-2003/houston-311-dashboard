import { lazy, Suspense, useEffect, useState } from "react";
import {
  ArrowUpRight,
  AudioLines,
  BarChart3,
  Layers3,
  MessageSquare,
} from "lucide-react";
import Overview from "./pages/Overview";
import type { Page } from "./types";
import { assistantEnabled } from "./config";
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Assistant = lazy(() => import("./pages/Assistant"));
const nav = [
  { id: "overview", label: "Overview", icon: Layers3 },
  { id: "dashboard", label: "Dashboard", icon: BarChart3 },
  { id: "assistant", label: "Data assistant", icon: MessageSquare },
] as const;
const visibleNav = nav.filter((n) => assistantEnabled || n.id !== "assistant");
function currentPage(): Page {
  const hash = window.location.hash.slice(1);
  if (hash === "assistant" && assistantEnabled) return hash;
  return hash === "dashboard" ? hash : "overview";
}
export default function App() {
  const [page, setPage] = useState<Page>(currentPage);
  const [visited, setVisited] = useState(false);
  useEffect(() => {
    const change = () => {
      setPage(currentPage());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    if (page === "assistant") setVisited(true);
    document.title = `${nav.find((n) => n.id === page)?.label} — H311`;
  }, [page]);
  return (
    <div className="app-shell">
      <a
        href="#main"
        className="skip-link"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      <header className="topbar">
        <a href="#overview" className="brand" aria-label="H311 overview">
          <span className="brand-mark">
            <AudioLines size={23} />
          </span>
          <strong>
            H311<span> / </span>
          </strong>
        </a>
        <nav aria-label="Main navigation">
          {visibleNav.map((n) => (
            <a
              key={n.id}
              href={`#${n.id}`}
              className={page === n.id ? "active" : ""}
              aria-current={page === n.id ? "page" : undefined}
            >
              <n.icon size={15} />
              {n.label}
            </a>
          ))}
        </nav>
        <span className="header-edition">
          HOUSTON 311 <span>2021–2025</span>
        </span>
      </header>
      <main id="main" tabIndex={-1} className="page-content">
        {page === "overview" && <Overview />}
        <Suspense
          fallback={
            <div className="empty-state" role="status">
              Loading workspace…
            </div>
          }
        >
          {page === "dashboard" && <Dashboard />}
          {(visited || page === "assistant") && (
            <div hidden={page !== "assistant"}>
              <Assistant />
            </div>
          )}
        </Suspense>
      </main>
      <footer className="footer">
        <div>
          <a href="#overview" className="footer-brand">
            H311 /
          </a>
          <p>Houston 311 service-request analysis.</p>
        </div>
        <div>
          <strong>INDEPENDENT ANALYTICS PROJECT</strong>
          <p>
            Houston 311 · 2021–2025 requests · CSV-derived snapshot
            <br />
            Portfolio exploration, not official city reporting.
          </p>
        </div>
        <div>
          <strong>BUILT WITH</strong>
          <p>
            React · TypeScript · Vite
            <br />
            Recharts · Lucide
          </p>
          <a href="#dashboard" className="text-button">
            Explore the methodology <ArrowUpRight size={14} />
          </a>
        </div>
      </footer>
    </div>
  );
}
