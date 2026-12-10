import { useEffect, useMemo, useState } from "react";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import {
  aggregate,
  blankFilters,
  caveatsFor,
  loadAnalytics,
  loadYearIndex,
  loadYearSummary,
  months,
  number,
} from "../data/analytics";
import { Chart, Methodology, Panel, StatCard } from "../components/Analytics";
import type { CubeRow, Filters, YearSummary } from "../types";

export default function Dashboard() {
  const [years, setYears] = useState<number[]>([]);
  const [year, setYear] = useState<number | null>(null);
  const [summary, setSummary] = useState<YearSummary | null>(null);
  const [rows, setRows] = useState<CubeRow[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [filters, setFilters] = useState<Filters>(blankFilters);

  useEffect(() => {
    const controller = new AbortController();
    loadYearIndex(controller.signal)
      .then((index) => {
        setYears(index.years.map((entry) => entry.year));
        setYear(index.defaultYear);
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Unable to load years");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (year == null) return;
    const controller = new AbortController();
    setError("");
    setRows(null);
    setFilters(blankFilters);
    Promise.all([
      loadYearSummary(year, controller.signal),
      loadAnalytics(controller.signal, year),
    ])
      .then(([nextSummary, nextRows]) => {
        setSummary(nextSummary);
        setRows(nextRows);
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Unable to load data");
      });
    return () => controller.abort();
  }, [year, retry]);

  const data = useMemo(() => aggregate(rows || [], filters), [rows, filters]);
  const active = Object.values(filters).filter(Boolean);
  const fields: { key: keyof Filters; label: string; options: string[] }[] = [
    { key: "month", label: "Month", options: months },
    {
      key: "department",
      label: "Department",
      options: Object.keys(summary?.departments || {}).sort(),
    },
    {
      key: "incident",
      label: "Incident type",
      options: Object.keys(summary?.incidents || {}).sort(),
    },
    {
      key: "status",
      label: "Status",
      options: Object.keys(summary?.statuses || {}).sort(),
    },
  ];

  return (
    <>
      <div className="page-heading">
        <div className="eyebrow">
          THE DATA EXPLORER / {year ?? "…"}
        </div>
        <h1>Houston 311 dashboard</h1>
        <p>
          Explore demand, workload, and closure time for the selected creation
          year.
        </p>
      </div>
      <div className="year-bar" aria-label="Select year">
        <span className="filter-title">Year</span>
        {years.map((value) => (
          <button
            key={value}
            type="button"
            className={value === year ? "year-chip year-chip-active" : "year-chip"}
            onClick={() => setYear(value)}
          >
            {value}
          </button>
        ))}
      </div>
      <div className="snapshot-notice">
        CSV-derived snapshot · Charts and KPIs reflect your selection. No live
        connection or automatic refresh.
        {summary?.coverageNote ? ` ${summary.coverageNote}` : ""}
      </div>
      <section className="filter-bar" aria-label="Dashboard filters">
        <span className="filter-title">
          <SlidersHorizontal size={18} /> Filters
        </span>
        {fields.map((f) => (
          <label key={f.key}>
            {f.label}
            <select
              value={filters[f.key]}
              onChange={(e) =>
                setFilters({ ...filters, [f.key]: e.target.value })
              }
            >
              <option value="">
                All {f.label.toLowerCase()}
                {f.key === "status" ? "es" : "s"}
              </option>
              {f.options.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        ))}
        <button
          className="secondary-button"
          onClick={() => setFilters(blankFilters)}
        >
          <RotateCcw size={15} /> Reset
        </button>
      </section>
      <div className="filter-summary" role="status">
        {rows ? `${number(data.total)} records displayed` : "Loading snapshot…"}
        <span>
          {active.length
            ? active.join(" / ")
            : "All records · no active filters"}
        </span>
      </div>
      {error ? (
        <div role="alert" className="empty-state">
          <h2>Snapshot unavailable</h2>
          <p>{error}</p>
          <button
            className="primary-button"
            onClick={() => setRetry(retry + 1)}
          >
            Retry loading
          </button>
        </div>
      ) : !rows || !summary ? (
        <div className="empty-state" role="status">
          Loading verified CSV summaries…
        </div>
      ) : (
        <>
          <section className="stats-grid">
            <StatCard
              label="Records in selection"
              value={number(data.total)}
              note="Row count; repeat cases retained"
            />
            <StatCard
              label="Service Completed"
              value={number(data.completed)}
              note={`${data.total ? ((data.completed / data.total) * 100).toFixed(1) : "0"}% of selected records`}
            />
            <StatCard
              label="Median resolution · selected records"
              value={
                data.medianResolution.medianHours === null
                  ? "—"
                  : `${data.medianResolution.medianHours.toFixed(1)} h`
              }
              note={
                data.medianResolution.medianHours === null
                  ? "No valid resolution data · 0 valid intervals"
                  : `${number(data.medianResolution.sampleCount)} valid intervals in the active filters; exact median, displayed to 1 decimal.`
              }
            />
            <StatCard
              label="Missing closure dates"
              value={number(data.missing)}
              note="Not automatically open requests"
            />
          </section>
          {!data.total ? (
            <div className="empty-state">
              <h2>No records match this combination.</h2>
              <p>
                Choose broader filters or reset to explore the full dataset.
              </p>
              <button
                className="primary-button"
                onClick={() => setFilters(blankFilters)}
              >
                Reset filters
              </button>
            </div>
          ) : (
            <>
              <Panel
                title="Service requests through the year"
                kicker="01 / MONTHLY VOLUME"
                note="Counts by local creation date"
              >
                <Chart
                  data={data.monthly}
                  kind="area"
                  label="Filtered monthly service records"
                />
              </Panel>
              <div className="dashboard-grid">
                <Panel
                  title="Most reported incidents"
                  kicker="02 / INCIDENT MIX"
                  note="Top eight categories in the selection"
                >
                  <Chart
                    data={data.incidents.slice(0, 8)}
                    label="Top incident categories"
                  />
                </Panel>
                <Panel
                  title="Department workload"
                  kicker="03 / RESPONSIBILITY"
                  note="Top eight departments in the selection"
                >
                  <Chart
                    data={data.departments.slice(0, 8)}
                    label="Department workload"
                  />
                </Panel>
                <Panel
                  title="How requests arrive"
                  kicker="04 / INTAKE CHANNELS"
                >
                  <Chart data={data.channels} label="Request channels" />
                </Panel>
                <Panel
                  title="Where requests stand"
                  kicker="05 / STATUS"
                  note="Top eight statuses; remaining statuses grouped as Other."
                >
                  <Chart
                    data={
                      data.statuses.length > 8
                        ? [
                            ...data.statuses.slice(0, 8),
                            {
                              name: "Other statuses",
                              count: data.statuses
                                .slice(8)
                                .reduce((sum, p) => sum + p.count, 0),
                            },
                          ]
                        : data.statuses
                    }
                    label="Status distribution"
                  />
                </Panel>
                <Panel
                  title="Time to closure"
                  kicker="06 / RESOLUTION"
                  note={`${number(data.valid)} selected records with usable, nonnegative creation-to-closure intervals. Median uses individual intervals, not these bins. Local elapsed hours; no business-hour or timezone adjustment.`}
                >
                  <Chart
                    data={data.resolution}
                    label="Resolution-time distribution"
                  />
                </Panel>
                <Panel
                  title="Closure dates and routed records"
                  kicker="07 / CLOSURE & WORKFLOW"
                >
                  <div className="review-number">{number(data.routed)}</div>
                  <h3>Routed records to review</h3>
                  <p>
                    Selected records marked “Routed,” without a closure date,
                    whose deadline precedes their extract timestamp.
                  </p>
                  <div className="callout">
                    A review cohort, not confirmed overdue work. Validate
                    workflow status, timestamp timezones, and deadline meaning
                    before assessing SLA compliance.
                  </div>
                  <p className="muted">
                    {number(data.missing)} selected records have no closure date
                    within the active filters. A missing closure date alone does
                    not confirm open or overdue work.
                  </p>
                </Panel>
              </div>
            </>
          )}
          <Methodology items={caveatsFor(summary)} />
        </>
      )}
    </>
  );
}
