export type Page = "overview" | "dashboard" | "assistant";
export interface Filters {
  month: string;
  department: string;
  incident: string;
  status: string;
}
export interface YearSummary {
  year: number;
  records: number;
  uniqueCases: number;
  repeatedCaseIds: number;
  missingClosure: number;
  validResolution: number;
  negativeResolution: number;
  medianHours: number;
  months: Record<string, number>;
  incidents: Record<string, number>;
  departments: Record<string, number>;
  channels: Record<string, number>;
  statuses: Record<string, number>;
  snapshotId: string;
  coverageNote?: string | null;
  columns?: number;
}
export interface AttentionIncident {
  incident: string;
  count: number;
  medianHours: number | null;
  validResolution?: number;
  missingClosure?: number;
  attentionScore: number;
}
export interface AttentionDepartment {
  department: string;
  count: number;
  medianHours: number | null;
  validResolution?: number;
  missingClosure?: number;
  attentionScore: number;
}
export interface AttentionPlace {
  place: string;
  count: number;
  medianHours: number | null;
  validResolution?: number;
  missingClosure?: number;
  attentionScore: number;
}
export interface YearAttention {
  year: number;
  formula?: string;
  incidents: AttentionIncident[];
  slowestIncidents?: AttentionIncident[];
  departments?: AttentionDepartment[];
  places?: AttentionPlace[];
  placeField?: string;
  notes?: string[];
  medianHours?: number;
  records?: number;
}
export interface YearIndexEntry {
  year: number;
  records: number;
  medianHours: number;
  missingClosure: number;
  snapshotId: string;
  coverageNote?: string | null;
  topAttention: AttentionIncident[];
}
export interface YearIndex {
  years: YearIndexEntry[];
  defaultYear: number | null;
  generated: string;
  notes: string[];
}
// Dimensions, records, missing closure, routed review candidates, valid durations,
// five duration bins, negative durations, then unrounded record-level duration hours.
export type CubeRow = [
  string,
  string,
  string,
  string,
  string,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number[],
];
export interface ResolutionMedian {
  medianHours: number | null;
  sampleCount: number;
}
export interface Point {
  name: string;
  count: number;
}
export type AssistantMode = "mock" | "openai";
export interface AssistantEvidence {
  kind: "calculation" | "document";
  source: string;
  detail: string;
}
export interface AssistantScope {
  month: string | null;
  department: string | null;
  incident: string | null;
  status: string | null;
  channel: string | null;
}
export interface Message {
  role: "user" | "assistant";
  text: string;
  source?: string;
  mode?: AssistantMode;
  evidence?: AssistantEvidence[];
  sampleCount?: number | null;
  caveats?: string[];
  filters?: AssistantScope;
}
export interface AssistantRequest {
  question: string;
  history: Message[];
}
export interface AssistantResponse {
  answer: string;
  source: string;
  mode: AssistantMode;
  supported: boolean;
  sampleCount: number | null;
  evidence: AssistantEvidence[];
  caveats: string[];
  filters: AssistantScope;
  results: { label: string; value: number }[];
  snapshotId: string;
}
export interface AssistantHealth {
  status: "ok";
  mode: AssistantMode;
  snapshotId: string;
}
