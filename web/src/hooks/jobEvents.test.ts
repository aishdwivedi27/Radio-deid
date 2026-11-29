import { describe, expect, it } from "vitest";
import { INITIAL, LOG_LIMIT, reduce, type JobEvent, type LiveJob } from "./jobEvents";

const RID = "S7DB2DCB7C0A0";
const ev = (type: JobEvent["type"], seq: number | null, data: Record<string, unknown> = {}): JobEvent => ({
  type, seq, data,
});

const STREAM: JobEvent[] = [
  ev("indexed", 1, { studies: 2, files: 9, reports_found: 1, reports_unmatched: 0, folders: [] }),
  ev("record_start", 2, { index: 1, total: 2, record_id: RID, folder: "f1" }),
  ev("record_ready", 3, { index: 1, total: 2, record_id: RID, state: "awaiting_review", n_images: 3,
    with_report: true, masked: 4, redactions: 7 }),
  ev("record_start", 4, { index: 2, total: 2, record_id: "S0000000000AA", folder: "f1" }),
  ev("record_failed", 5, { index: 2, total: 2, record_id: "S0000000000AA", error: "processing_failed" }),
  ev("finished", 6, { status: "finished", balanced: true, summary: { status: "finished", done: 2, total: 2 } }),
];

const run = (events: JobEvent[], from: LiveJob = INITIAL) => events.reduce(reduce, from);

describe("job events reducer", () => {
  it("counts records, images, masked regions, redactions and failures", () => {
    const s = run(STREAM);
    expect([s.studies, s.files, s.reportsFound, s.started, s.ready, s.failed]).toEqual([2, 9, 1, 2, 1, 1]);
    expect([s.images, s.masked, s.redactions]).toEqual([3, 4, 7]);
    expect(s.ended).toBe("finished");
    expect(s.summary?.done).toBe(2);
    expect(s.log.map((l) => l.text)).toEqual([
      `1/2 ${RID} ready: awaiting review, 3 images, report matched`,
      "2/2 S0000000000AA failed: processing error",
    ]);
  });

  it("ignores events replayed after a reconnect (Last-Event-ID)", () => {
    const once = run(STREAM);
    expect(run(STREAM, once)).toEqual(once);
  });

  it("takes heartbeat snapshots without an id", () => {
    const s = run([ev("progress", null, { status: "running", done: 1, total: 2 })]);
    expect(s.summary?.status).toBe("running");
    expect(s.lastSeq).toBe(0);
  });

  it("keeps the last 500 log lines", () => {
    const many = Array.from({ length: LOG_LIMIT + 20 }, (_, i) =>
      ev("record_excluded", i + 1, { index: i + 1, total: 600, record_id: RID, reason: "AGE_UNDER_18" }));
    const s = run(many);
    expect(s.log).toHaveLength(LOG_LIMIT);
    expect(s.log[0].seq).toBe(21);
    expect(s.excluded).toBe(LOG_LIMIT + 20);
  });

  it("shows the error message of a failed job", () => {
    const s = run([ev("error", 1, { code: "key_missing", message: "The key is missing." })]);
    expect([s.ended, s.error]).toEqual(["error", "The key is missing."]);
  });
});
