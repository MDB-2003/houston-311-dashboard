import fallbackSummary from "./summary.json";
import type {
  CubeRow,
  Filters,
  Point,
  ResolutionMedian,
  YearAttention,
  YearIndex,
  YearSummary,
} from "../types";

export const number = (value: number) => value.toLocaleString("en-US");
export const months = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
export const blankFilters: Filters = {
  month: "",
  department: "",
  incident: "",
  status: "",
};
export const points = (values: Record<string, number>): Point[] =>
  Object.entries(values)
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count);

/** Bundled fallback when year index is unavailable. */
export const findings = fallbackSummary as YearSummary;

export function caveatsFor(summary: YearSummary): [string, string][] {
  const year = summary.year ?? 2025;
  return [
    [
      "Records, not unique cases",
      `${number(summary.records)} rows contain ${number(summary.uniqueCases)} unique nonmissing case numbers. ${summary.repeatedCaseIds} case IDs repeat; no records were deduplicated.`,
    ],
    [
      "A missing date is not an open case",
      "Missing closure dates alone do not establish open work or overdue requests. Routed records and deadline semantics require workflow validation before any SLA conclusion.",
    ],
    [
      "Resolution has a denominator",
      `Elapsed local creation-to-closure time uses ${number(summary.validResolution)} nonnegative, valid timestamp pairs. Missing or invalid pairs and ${number(summary.negativeResolution)} negative intervals are excluded. No business-hour adjustment is applied.`,
    ],
    [
      "An observation window, not a live feed",
      `Requests were created in ${year}. Closures may extend past year-end. This is a static CSV-derived snapshot, not a live city connection. No automatic scrape refreshes this site.`,
    ],
  ];
}

export const caveats = caveatsFor(findings);

export function monthlyFrom(summary: YearSummary) {
  return months.map((name) => ({
    name,
    count: summary.months[name] || 0,
  }));
}

export const monthly = monthlyFrom(findings);

export function exactResolutionMedian(rows: CubeRow[]): ResolutionMedian {
  const samples: number[] = [];
  for (const row of rows) {
    for (const hours of row[15]) samples.push(hours);
  }
  const sampleCount = samples.length;
  if (sampleCount === 0) return { medianHours: null, sampleCount };
  samples.sort((a, b) => a - b);
  const middle = Math.floor(sampleCount / 2);
  return {
    medianHours:
      sampleCount % 2 === 1
        ? samples[middle]
        : (samples[middle - 1] + samples[middle]) / 2,
    sampleCount,
  };
}

export function aggregate(rows: CubeRow[], filters: Filters) {
  const selected = rows.filter(
    (r) =>
      (!filters.month || r[0] === filters.month) &&
      (!filters.department || r[1] === filters.department) &&
      (!filters.incident || r[2] === filters.incident) &&
      (!filters.status || r[3] === filters.status),
  );
  const maps: Record<string, number>[] = [{}, {}, {}, {}, {}];
  let total = 0,
    missing = 0,
    routed = 0,
    valid = 0;
  const bins = [0, 0, 0, 0, 0];
  for (const r of selected) {
    total += r[5];
    missing += r[6];
    routed += r[7];
    valid += r[8];
    for (const i of [0, 1, 2, 3, 4] as const) {
      maps[i][r[i]] = (maps[i][r[i]] || 0) + r[5];
      bins[i] += Number(r[9 + i]);
    }
  }
  return {
    total,
    missing,
    routed,
    valid,
    medianResolution: exactResolutionMedian(selected),
    completed: maps[3]["Service Completed"] || 0,
    monthly: months
      .filter((m) => !filters.month || m === filters.month)
      .map((name) => ({ name, count: maps[0][name] || 0 })),
    departments: points(maps[1]),
    incidents: points(maps[2]),
    statuses: points(maps[3]),
    channels: points(maps[4]),
    resolution: [
      "< 24 hours",
      "1–3 days",
      "3–7 days",
      "7–30 days",
      "30+ days",
    ].map((name, i) => ({ name, count: bins[i] })),
  };
}

export async function loadYearIndex(signal?: AbortSignal): Promise<YearIndex> {
  const response = await fetch(`${import.meta.env.BASE_URL}data/years/index.json`, {
    signal,
  });
  if (!response.ok) {
    return {
      years: [
        {
          year: findings.year ?? 2025,
          records: findings.records,
          medianHours: findings.medianHours,
          missingClosure: findings.missingClosure,
          snapshotId: findings.snapshotId,
          topAttention: [],
        },
      ],
      defaultYear: findings.year ?? 2025,
      generated: "",
      notes: ["Using bundled single-year summary; multi-year index not published yet."],
    };
  }
  return response.json();
}

export async function loadYearSummary(
  year: number,
  signal?: AbortSignal,
): Promise<YearSummary> {
  const response = await fetch(
    `${import.meta.env.BASE_URL}data/years/${year}/summary.json`,
    { signal },
  );
  if (!response.ok) {
    if ((findings.year ?? 2025) === year) return findings as YearSummary;
    throw new Error(`Summary for ${year} could not be loaded.`);
  }
  return response.json();
}

export async function loadYearAttention(
  year: number,
  signal?: AbortSignal,
): Promise<YearAttention> {
  const response = await fetch(
    `${import.meta.env.BASE_URL}data/years/${year}/attention.json`,
    { signal },
  );
  if (!response.ok) return { year, incidents: [] };
  const data = await response.json();
  return {
    year: typeof data.year === "number" ? data.year : year,
    formula: typeof data.formula === "string" ? data.formula : undefined,
    incidents: Array.isArray(data.incidents) ? data.incidents : [],
    slowestIncidents: Array.isArray(data.slowestIncidents)
      ? data.slowestIncidents
      : [],
    departments: Array.isArray(data.departments) ? data.departments : [],
    places: Array.isArray(data.places) ? data.places : [],
    placeField:
      typeof data.placeField === "string" ? data.placeField : undefined,
    notes: Array.isArray(data.notes) ? data.notes : [],
    medianHours:
      typeof data.medianHours === "number" ? data.medianHours : undefined,
    records: typeof data.records === "number" ? data.records : undefined,
  };
}

export async function loadAnalytics(
  signal: AbortSignal,
  year?: number,
  snapshotId?: string,
): Promise<CubeRow[]> {
  const id = snapshotId || findings.snapshotId;
  const url = year
    ? `${import.meta.env.BASE_URL}data/years/${year}/snapshot.json`
    : `${import.meta.env.BASE_URL}data/snapshots/${id}.json`;
  const response = await fetch(url, { signal });
  if (!response.ok)
    throw new Error(
      "The analytics snapshot could not be loaded. Please retry.",
    );
  const data = await response.json();
  // Year files carry their own ID; the default snapshot must match the one this build was made for.
  const expected =
    snapshotId || (year ? String(data?.meta?.snapshotId) : id);
  return validateSnapshot(data, expected);
}

export function validateSnapshot(data: unknown, expectedId: string): CubeRow[] {
  if (
    !data ||
    typeof data !== "object" ||
    !("meta" in data) ||
    !data.meta ||
    typeof data.meta !== "object" ||
    !("snapshotId" in data.meta) ||
    data.meta.snapshotId !== expectedId
  ) {
    throw new Error(
      "Snapshot version mismatch. Refresh the page or rebuild the matching data snapshot.",
    );
  }
  if (
    !("rows" in data) ||
    !Array.isArray(data.rows) ||
    !data.rows.every(
      (row: unknown) =>
        Array.isArray(row) &&
        row.length === 16 &&
        row.slice(0, 5).every((value) => typeof value === "string") &&
        row
          .slice(5, 15)
          .every(
            (value) =>
              typeof value === "number" &&
              Number.isSafeInteger(value) &&
              value >= 0,
          ) &&
        Array.isArray(row[15]) &&
        row[15].length === row[8] &&
        row[15].every(
          (value: unknown) =>
            typeof value === "number" && Number.isFinite(value) && value >= 0,
        ),
    )
  )
    throw new Error("Invalid analytics snapshot rows.");
  return data.rows as CubeRow[];
}
