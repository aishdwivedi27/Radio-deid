// Job progress from the SSE stream (SPEC §8), reduced into counters, a log and the latest summary.
// Payloads carry record IDs, folder keys and counts only. The server replays stored events from the start
// (or from Last-Event-ID), so replaying them through this reducer rebuilds the same state.
import type { JobSummary } from "../api/jobs";

export const LOG_LIMIT = 500;
export const END_EVENTS = ["finished", "cancelled", "error"] as const;
export const EVENT_TYPES = [
  "indexed", "record_start", "record_ready", "record_excluded", "record_skipped", "record_failed",
  "progress", ...END_EVENTS,
] as const;

export type EventType = (typeof EVENT_TYPES)[number];
export type Payload = Record<string, unknown>;

export interface LogLine {
  seq: number;
  text: string;
  tone: "ok" | "warn" | "bad" | "info";
}

export interface LiveJob {
  lastSeq: number;
  studies: number | null; // from "indexed"
  files: number | null;
  reportsFound: number | null;
  reportsUnmatched: number | null;
  started: number;
  ready: number;
  images: number;
  masked: number;
  redactions: number;
  excluded: number;
  skipped: number;
  failed: number;
  summary: JobSummary | null; // latest "progress" snapshot or the summary carried by the end event
  ended: "finished" | "cancelled" | "error" | null;
  error: string | null;
  log: LogLine[];
}

export const INITIAL: LiveJob = {
  lastSeq: 0, studies: null, files: null, reportsFound: null, reportsUnmatched: null, started: 0, ready: 0,
  images: 0, masked: 0, redactions: 0, excluded: 0, skipped: 0, failed: 0, summary: null, ended: null,
  error: null, log: [],
};

export interface JobEvent {
  type: EventType;
  seq: number | null; // null for heartbeat "progress" snapshots (no id)
  data: Payload;
}

const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

function line(e: JobEvent, text: string, tone: LogLine["tone"]): LogLine {
  return { seq: e.seq ?? 0, text: `${num(e.data.index)}/${num(e.data.total)} ${str(e.data.record_id)} ${text}`, tone };
}

function withLog(state: LiveJob, entry: LogLine): LiveJob {
  const log = state.log.length >= LOG_LIMIT ? [...state.log.slice(1 - LOG_LIMIT), entry] : [...state.log, entry];
  return { ...state, log };
}

function readyText(d: Payload): string {
  const state = str(d.state) === "auto_qa_failed" ? "auto-QA failed" : "awaiting review";
  const images = `${num(d.n_images)} image${num(d.n_images) === 1 ? "" : "s"}`;
  const report = d.with_report ? "report matched" : "no report";
  return `ready: ${state}, ${images}, ${report}`;
}

function onRecord(state: LiveJob, e: JobEvent): LiveJob {
  const d = e.data;
  switch (e.type) {
    case "record_start":
      return { ...state, started: state.started + 1 };
    case "record_ready": {
      const next = { ...state, ready: state.ready + 1, images: state.images + num(d.n_images),
        masked: state.masked + num(d.masked), redactions: state.redactions + num(d.redactions) };
      return withLog(next, line(e, readyText(d), str(d.state) === "auto_qa_failed" ? "bad" : "ok"));
    }
    case "record_excluded":
      return withLog({ ...state, excluded: state.excluded + 1 }, line(e, `skipped: ${str(d.reason)}`, "warn"));
    case "record_skipped":
      return withLog({ ...state, skipped: state.skipped + 1 }, line(e, `skipped: ${str(d.reason)}`, "warn"));
    case "record_failed":
      return withLog({ ...state, failed: state.failed + 1 }, line(e, "failed: processing error", "bad"));
    default:
      return state;
  }
}

export function reduce(state: LiveJob, e: JobEvent): LiveJob {
  if (e.seq !== null) {
    if (e.seq <= state.lastSeq) return state; // replayed after a reconnect
    state = { ...state, lastSeq: e.seq };
  }
  const d = e.data;
  switch (e.type) {
    case "indexed":
      return { ...state, studies: num(d.studies), files: num(d.files), reportsFound: num(d.reports_found),
        reportsUnmatched: num(d.reports_unmatched) };
    case "progress":
      return { ...state, summary: d as unknown as JobSummary };
    case "finished":
    case "cancelled":
      return { ...state, ended: e.type, summary: (d.summary as JobSummary | undefined) ?? state.summary };
    case "error":
      return { ...state, ended: "error", error: str(d.message) || "The job stopped with an error." };
    default:
      return onRecord(state, e);
  }
}
