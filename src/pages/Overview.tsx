import { useEffect, useState } from "react";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { Chart, Methodology, Panel, StatCard } from "../components/Analytics";
import {
  caveatsFor,
  loadYearAttention,
  loadYearIndex,
  loadYearSummary,
  monthlyFrom,
  number,
  points,
} from "../data/analytics";
import type { YearAttention, YearIndex, YearSummary } from "../types";
import { assistantEnabled } from "../config";

const duration = (hours: number) =>
  hours < 48 ? `${hours.toFixed(1)} hours` : `${(hours / 24).toFixed(1)} days`;

function RankList({
  rows,
}: {
  rows: {
    key: string;
    label: string;
    count: number;
    medianHours?: number | null;
    score: number;
  }[];
}) {
  const max = rows[0]?.score || 1;
  return (
    <div className="ranking">
      {rows.map((row, i) => (
        <div className="rank-row" key={row.key}>
          <span className="index">0{i + 1}</span>
          <div>
            <span>{row.label}</span>
            <div className="track">
              <i style={{ width: `${(row.score / max) * 100}%` }} />
            </div>
          </div>
          <strong>
            {number(row.count)}
            {row.medianHours != null ? ` · ${duration(row.medianHours)}` : ""}
          </strong>
        </div>
      ))}
    </div>
  );
}

export default function Overview() {
  const [index, setIndex] = useState<YearIndex | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [summary, setSummary] = useState<YearSummary | null>(null);
  const [attention, setAttention] = useState<YearAttention | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    loadYearIndex(controller.signal)
      .then((data) => {
        setIndex(data);
        setYear(data.defaultYear);
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Unable to load year index");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (year == null) return;
    const controller = new AbortController();
    setError("");
    Promise.all([
      loadYearSummary(year, controller.signal),
      loadYearAttention(year, controller.signal),
    ])
      .then(([nextSummary, nextAttention]) => {
        setSummary(nextSummary);
        setAttention(nextAttention);
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Unable to load year summary");
      });
    return () => controller.abort();
  }, [year]);

  const busiestMonth = summary
    ? Object.entries(summary.months).sort((a, b) => b[1] - a[1])[0]
    : null;
  const monthly = summary ? monthlyFrom(summary) : [];
  const incidentPoints = summary ? points(summary.incidents) : [];
  const incidents = attention?.incidents || [];
  const slowest = attention?.slowestIncidents || [];
  const departments = attention?.departments || [];
  const places = attention?.places || [];
  const withMedian = departments.filter((d) => d.medianHours != null);
  const busiestDepartments = [...departments]
    .sort((a, b) => b.count - a.count)
    .slice(0, 5);
  const fastestDepartments = [...withMedian]
    .sort((a, b) => (a.medianHours ?? 0) - (b.medianHours ?? 0))
    .slice(0, 5);
  const slowestDepartments = [...withMedian]
    .sort((a, b) => (b.medianHours ?? 0) - (a.medianHours ?? 0))
    .slice(0, 5);

  return (
    <>
      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow">HOUSTON 311 · FIVE-YEAR SERVICE REQUESTS</div>
          <h1>Houston’s service requests, explained.</h1>
          <p>
            Explore five years of 311 demand (2021–2025): what residents report,
            which departments carry the load, and how long tickets take to close.
          </p>
          <div className="hero-actions">
            <a className="primary-button" href="#dashboard">
              Explore dashboard <ArrowUpRight size={16} />
            </a>
            {assistantEnabled && (
              <a className="text-button" href="#assistant">
                Ask a question <ArrowRight size={16} />
              </a>
            )}
          </div>
        </div>
        <div className="hero-source">
          <strong>About this dataset</strong>
          <p>
            Manual one-time City exports for 2021–2025.
            <br />
            Static summaries — no automatic scrape or live feed.
            <br />
            2021 covers Jul–Dec only (City Jan–Jun link is 404).
          </p>
          <a
            className="text-button"
            href="#methodology"
            onClick={(e) => {
              e.preventDefault();
              document.getElementById("methodology")?.scrollIntoView();
            }}
          >
            Read methodology <ArrowRight size={14} />
          </a>
        </div>
      </section>

      <div className="year-bar" aria-label="Select year">
        <span className="filter-title">Year</span>
        {(index?.years || []).map((entry) => (
          <button
            key={entry.year}
            type="button"
            className={
              entry.year === year ? "year-chip year-chip-active" : "year-chip"
            }
            onClick={() => setYear(entry.year)}
          >
            {entry.year}
          </button>
        ))}
      </div>

      {error ? (
        <div role="alert" className="empty-state">
          <h2>Year data unavailable</h2>
          <p>{error}</p>
        </div>
      ) : !summary ? (
        <div className="empty-state" role="status">
          Loading year summaries…
        </div>
      ) : (
        <>
          <div className="section-heading inline">
            <div>
              <span className="eyebrow">THE YEAR AT A GLANCE</span>
              <h2>{summary.year} at a glance</h2>
            </div>
            <span className="muted">
              {summary.coverageNote || `Creation year ${summary.year}`}
            </span>
          </div>
          <Panel title={`Three things to know about ${summary.year}`} kicker="IN PLAIN ENGLISH">
            <ul>
              {incidentPoints[0] && (
                <li>
                  The most reported problem was <strong>{incidentPoints[0].name}</strong>, with{" "}
                  {number(incidentPoints[0].count)} requests.
                </li>
              )}
              <li>
                Half of the requests with a recorded closing time were closed within{" "}
                <strong>{duration(summary.medianHours)}</strong>.
              </li>
              {incidents[0]?.medianHours != null && (
                <li>
                  <strong>{incidents[0].incident}</strong> stands out as both common and slow:{" "}
                  {number(incidents[0].count)} requests, half of them taking longer than{" "}
                  {duration(incidents[0].medianHours)} to close.
                </li>
              )}
            </ul>
          </Panel>
          <section className="stats-grid">
            <StatCard
              label="Service records analyzed"
              value={number(summary.records)}
              note={`${number(summary.uniqueCases)} unique case numbers`}
            />
            <StatCard
              label={
                busiestMonth
                  ? `Busiest month · ${busiestMonth[0]}`
                  : "Busiest month"
              }
              value={busiestMonth ? number(busiestMonth[1]) : "—"}
              note="Records by local creation month"
            />
            <StatCard
              label="Typical time to close"
              value={duration(summary.medianHours)}
              note={`Median of ${number(summary.validResolution)} requests with a closing time`}
            />
            <StatCard
              label="Missing closure dates"
              value={number(summary.missingClosure)}
              note="Does not imply open or overdue"
            />
          </section>

          <div className="section-heading inline">
            <div>
              <span className="eyebrow">NEEDS ATTENTION</span>
              <h2>Common problems that are slow to close</h2>
            </div>
            <span className="muted">
              Ranked by how often it is reported and how long it takes (not a City target)
            </span>
          </div>
          <Panel
            title={`Priority incidents · ${summary.year}`}
            kicker="00 / ATTENTION"
            note="Number of requests · typical time to close"
          >
            <RankList
              rows={(incidents.length
                ? incidents
                : incidentPoints.slice(0, 5).map((p) => ({
                    incident: p.name,
                    count: p.count,
                    medianHours: null,
                    attentionScore: p.count,
                  }))
              )
                .slice(0, 5)
                .map((item) => ({
                  key: item.incident,
                  label: item.incident,
                  count: item.count,
                  medianHours: item.medianHours,
                  score: item.attentionScore,
                }))}
            />
          </Panel>

          <div className="overview-grid">
            <Panel
              title="Taking longer to close"
              kicker="01 / SLOW CLOSURE"
              note="Longest typical time to close (at least 50 requests; not a City target)"
            >
              <RankList
                rows={slowest.slice(0, 5).map((item) => ({
                  key: item.incident,
                  label: item.incident,
                  count: item.count,
                  medianHours: item.medianHours,
                  score: item.medianHours ?? item.count,
                }))}
              />
            </Panel>
            <Panel
              title="Places with the most reports"
              kicker="02 / SUPER NEIGHBORHOOD"
              note="Highest request volume by Super Neighborhood (addresses not published)"
            >
              {places.length ? (
                <RankList
                  rows={places.slice(0, 5).map((item) => ({
                    key: item.place,
                    label: item.place,
                    count: item.count,
                    medianHours: item.medianHours,
                    score: item.count,
                  }))}
                />
              ) : (
                <p className="muted">
                  Place rankings unavailable for this year until silver includes
                  Super Neighborhood.
                </p>
              )}
            </Panel>
          </div>

          <div className="section-heading inline">
            <div>
              <span className="eyebrow">DEPARTMENTS</span>
              <h2>Workload and closure pace</h2>
            </div>
            <span className="muted">
              Volume is a workload proxy — not staffing or labour capacity
            </span>
          </div>
          <div className="overview-grid">
            <Panel
              title="Highest request volume"
              kicker="03 / WORKLOAD PROXY"
              note="Departments handling the most records (not staffing)"
            >
              <RankList
                rows={busiestDepartments.map((item) => ({
                  key: item.department,
                  label: item.department,
                  count: item.count,
                  medianHours: item.medianHours,
                  score: item.count,
                }))}
              />
            </Panel>
            <Panel
              title="Faster median closure"
              kicker="04 / FASTER PACE"
              note="Shortest typical time to close among busy departments"
            >
              <RankList
                rows={fastestDepartments.map((item) => ({
                  key: item.department,
                  label: item.department,
                  count: item.count,
                  medianHours: item.medianHours,
                  score: 1 / Math.max(item.medianHours ?? 1, 0.001),
                }))}
              />
            </Panel>
          </div>
          <Panel
            title={`Slower median closure · ${summary.year}`}
            kicker="05 / SLOWER PACE"
            note="Longest typical time to close among busy departments"
          >
            <RankList
              rows={slowestDepartments.map((item) => ({
                key: item.department,
                label: item.department,
                count: item.count,
                medianHours: item.medianHours,
                score: item.medianHours ?? item.count,
              }))}
            />
          </Panel>

          <div className="overview-grid">
            <Panel
              title="Monthly service requests"
              kicker="06 / REQUEST ACTIVITY"
              note={`Records by creation month · ${summary.year}`}
            >
              <Chart
                data={monthly}
                kind="area"
                label={`Monthly service requests in ${summary.year}`}
              />
              <div className="chart-footnote">
                <span>
                  <i className="live-dot" /> Service records
                </span>
                {busiestMonth ? (
                  <span>
                    {busiestMonth[0]} peaks at {number(busiestMonth[1])}
                  </span>
                ) : null}
              </div>
            </Panel>
            <Panel title="Most common incident types" kicker="07 / MOST REPORTED">
              <div className="ranking">
                {incidentPoints.slice(0, 5).map((p, i) => (
                  <div className="rank-row" key={p.name}>
                    <span className="index">0{i + 1}</span>
                    <div>
                      <span>{p.name}</span>
                      <div className="track">
                        <i
                          style={{
                            width: `${(p.count / incidentPoints[0].count) * 100}%`,
                          }}
                        />
                      </div>
                    </div>
                    <strong>{number(p.count)}</strong>
                  </div>
                ))}
              </div>
              <a className="text-button" href="#dashboard">
                Explore all incident types <ArrowRight size={16} />
              </a>
            </Panel>
          </div>
          {assistantEnabled && (
            <section className="assistant-promo">
              <div>
                <h2>Questions about the findings?</h2>
                <p>
                  The data assistant returns calculations, source evidence, and
                  limitations for the bundled default year.
                </p>
              </div>
              <a className="secondary-button" href="#assistant">
                Open data assistant <ArrowRight size={16} />
              </a>
            </section>
          )}
          <Methodology
            items={[
              ...caveatsFor(summary),
              [
                "Workload is not labour",
                "Department volume is a request-count proxy. It does not measure staffing levels or labour capacity.",
              ],
              [
                "Place is Super Neighborhood",
                "Place rankings use Customer Super Neighborhood aggregates only. Addresses are not published.",
              ],
            ]}
          />
        </>
      )}
    </>
  );
}
