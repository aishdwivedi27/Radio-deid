// Review queue (SPEC §6.3): flagged, auto-QA-failed and own-job records cannot be batch approved; the batch
// sends the shared ticks and shows the outcome after the selection clears.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PendingItem } from "../../api/review";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { item, OPTIONS, RID, RID2, RID3 } from "./fixtures";
import { batchBlock } from "./ReviewQueuePage";

const FLAGGED = "S0A0A0A0A0A01";
const FAILED = "S0B0B0B0B0B02";
const OWN = "S0C0C0C0C0C03";
const QUEUE: PendingItem[] = [
  item(RID), item(RID2, { modalities: ["CT"] }), item(RID3),
  item(FLAGGED, { review_flags: ["A7-I"] }), item(FAILED, { state: "auto_qa_failed" }),
  item(OWN, { self_review_blocked: true }),
];

let posted: unknown[];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  posted = [];
  window.location.hash = "#/review";
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = url.split("?")[0];
    if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: true, banner: "Pre-approval mode — synthetic data only." });
    if (path === "/api/auth/me") return json(200, { user_id: "u2", username: "reviewer1", roles: ["reviewer"], stage: "active", csrf_token: "c1", permissions: ["pending.view", "records.review"] });
    if (path === "/api/pending/options") return json(200, OPTIONS);
    if (path === "/api/pending") return json(200, QUEUE);
    if (path === "/api/pending/approve-batch") {
      posted.push(JSON.parse(String(init.body)));
      return json(200, { finalised: 1, failed: 1, results: [
        { record_id: RID, status: "finalised", message: "" },
        { record_id: RID2, status: "refused", message: "Choose a finding category." }] });
    }
    return json(404, { error: "not_found", message: path });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const box = (rid: string) => screen.getByLabelText(`Select ${rid}`) as HTMLInputElement;

describe("Review queue", () => {
  it("explains why a record cannot go into a batch", () => {
    expect(batchBlock(item(RID))).toBeNull();
    expect(batchBlock(item(FLAGGED, { review_flags: ["PREGNANCY_CHECK"] }))).toMatch(/Review flag/);
    expect(batchBlock(item(FAILED, { state: "auto_qa_failed" }))).toBe("Auto-QA failed");
    expect(batchBlock(item(OWN, { self_review_blocked: true }))).toBe("You started this job");
  });

  it("disables batch selection for flagged, failed and own-job records", async () => {
    render(<SessionProvider><App /></SessionProvider>);
    await screen.findByRole("link", { name: RID });
    expect(box(RID).disabled).toBe(false);
    expect(box(FLAGGED).disabled).toBe(true);
    expect(box(FAILED).disabled).toBe(true);
    expect(box(OWN).disabled).toBe(true);
  });

  it("needs the face tick for CT and shows the outcome", async () => {
    render(<SessionProvider><App /></SessionProvider>);
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(`Select ${RID}`));
    await user.click(box(RID2));
    const go = screen.getByRole("button", { name: "Approve 2" }) as HTMLButtonElement;
    await user.click(screen.getByLabelText(/No recognisable person/));
    expect(go.disabled).toBe(true);
    await user.click(screen.getByLabelText(/No face visible/));
    await user.click(go);
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toMatchObject({ record_ids: [RID, RID2], finding_category: null,
      checks: { no_sensitive_context: true, no_face_visible: true } });
    expect(await screen.findByText("1 finalised, 1 not approved.")).toBeTruthy();
    expect(screen.getByText(/Choose a finding category/)).toBeTruthy();
  });
});
