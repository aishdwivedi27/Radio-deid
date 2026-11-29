// Skip spot-check row: shows where the study is and records confirm / wrong skip (TR-ELIG-13).
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ExclusionRow } from "../../api/jobs";
import { FREE_TEXT_WARNING, SkipRow } from "./SkipRow";

const JOB = "J20261129-101500-ab12";
const ROW: ExclusionRow = {
  study_key: "a".repeat(64), source_path: "DEMO_US/case2", file_names: "IM1.dcm", file_count: "1",
  modality: "US", reason: "Patient under 18", rule_id: "AGE_UNDER_18", evidence: "age 016Y", other_matches: "",
  open_path: ["D:\\inbox\\DEMO_US\\case2"],
};

let calls: { url: string; body: unknown }[];

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return new Response(JSON.stringify({ status: "recorded" }), { status: 200 });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SkipRow", () => {
  it("shows the open path, rule and evidence, and the free-text warning", () => {
    render(<SkipRow jobId={JOB} row={ROW} />);
    expect(screen.getByText("D:\\inbox\\DEMO_US\\case2")).toBeTruthy();
    expect(screen.getByRole("heading").textContent).toContain("AGE_UNDER_18");
    expect(screen.getByText(/age 016Y/)).toBeTruthy();
    expect(screen.getByText(FREE_TEXT_WARNING)).toBeTruthy();
  });

  it("records a wrong skip with the note", async () => {
    render(<SkipRow jobId={JOB} row={ROW} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Note (optional)"), "age read from wrong tag");
    await user.click(screen.getByRole("button", { name: "Wrong skip" }));
    expect(await screen.findByText("Recorded: wrong skip.")).toBeTruthy();
    expect(calls).toEqual([{ url: `/api/jobs/${JOB}/exclusions/${ROW.study_key}/verify`,
      body: { result: "wrong_skip", note: "age read from wrong tag" } }]);
    expect(screen.queryByRole("button", { name: "Skip was right" })).toBeNull();
  });
});
