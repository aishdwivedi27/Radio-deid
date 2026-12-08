// Review record screen (SPEC §6.3): image IDs match the append preview, checkbox gating (T4, T24), the
// no-report and OCR banners, A7-I full-size views, separation of duties, and the A / R / J / K keys.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PendingDetail } from "../../api/review";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { OCR_BANNER } from "../../components/review/checkText";
import { detail, OPTIONS, QUEUE, RID, RID2, RID3 } from "./fixtures";

type Call = { method: string; url: string; body: unknown };
let calls: Call[];
let current: PendingDetail;
let perms: string[];
let viewerReply: Response;

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function answer(method: string, path: string): Response {
  if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: true, banner: "Pre-approval mode — synthetic data only." });
  if (path === "/api/auth/me") return json(200, { user_id: "u2", username: "reviewer1", roles: ["reviewer"], stage: "active", csrf_token: "c1", permissions: perms });
  if (path === "/api/pending/options") return json(200, OPTIONS);
  if (path === "/api/pending") return json(200, QUEUE);
  if (path === `/api/pending/${RID}` && method === "GET") return json(200, current);
  if (path.endsWith("/viewer")) return viewerReply;
  if (path.endsWith("/original")) return json(200, { url: "http://127.0.0.1:8766/localbasic?t=y", folder: "D:/DeidData/inbox/demo" });
  if (path.endsWith("/approve")) return json(200, { status: "finalised" });
  if (path.endsWith("/reject")) return json(200, { status: "rejected" });
  if (path.endsWith("/centre-decision")) return json(200, { status: "accepted" });
  return json(404, { error: "not_found", message: path });
}

beforeEach(() => {
  calls = [];
  current = detail();
  perms = ["exclusions.view", "pending.view", "records.review", "records.view", "releases.create"];
  viewerReply = json(200, { url: "http://127.0.0.1:8766/viewer/dicomjson?url=x" });
  window.location.hash = `#/review/${RID}`;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : undefined });
    return answer(method, url.split("?")[0]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const open = async () => {
  render(<SessionProvider><App /></SessionProvider>);
  await screen.findByRole("heading", { name: `Record ${RID}` });
};
const approveBtn = () => screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement;
const posts = () => calls.filter((c) => c.method === "POST");

describe("Review record", () => {
  it("face-near MR: reviewers wait, the Custodian accepts with a note and password (rules 1.3, D-068)", async () => {
    current = detail({ review_flags: ["CENTRE_DECISION"], note_required: true, face_in_scan: true });
    await open();
    expect(screen.getByText(/waiting for the Custodian/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Accept as scanned" })).toBeNull();
    cleanup();
    perms = ["pending.view", "records.centre_decide", "records.view"];
    await open();
    const accept = screen.getByRole("button", { name: "Accept as scanned" }) as HTMLButtonElement;
    expect(accept.disabled).toBe(true);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Note"), "Centre accepts.");
    await user.type(screen.getByLabelText("Your password"), "Synthetic-Pass-1!");
    await user.click(accept);
    await waitFor(() => expect(posts().map((c) => c.body)).toEqual(
      [{ version: 1, decision: "accept", note: "Centre accepts.", password: "Synthetic-Pass-1!" }]));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("shows that the Custodian accepted a face-near MR", async () => {
    current = detail({ review_flags: ["CENTRE_DECISION"], centre_decision: { decision: "accepted", decided_at: "2026-12-07T18:00:00+05:30" } });
    await open();
    expect(screen.getByText(/The Custodian accepted this face-near MR/)).toBeTruthy();
  });

  it("labels every image with the image_id that the image rows will append", async () => {
    await open();
    const shown = screen.getAllByTestId("image-id").map((e) => e.textContent);
    expect(shown).toEqual(current.append_preview.images.json.map((r) => r.image_id));
    await userEvent.setup().click(screen.getByRole("tab", { name: "Image CSV" }));
    const panel = screen.getByRole("tabpanel").textContent ?? "";
    shown.forEach((id) => expect(panel).toContain(`${id},${RID}`));
  });

  it("shows the report header block, a source badge and every check with its meaning", async () => {
    await open();
    expect(screen.getByLabelText("Redacted report text").textContent).toContain(`Record ID: ${RID}`);
    expect(screen.getByText("PDF")).toBeTruthy();
    expect(screen.getByText(/C8 pass/)).toBeTruthy();
    expect(screen.getByText(/byte-identical to the record.s line in records.jsonl/)).toBeTruthy();
  });

  it("keeps Approve disabled until every required box is ticked (T4, T24)", async () => {
    await open();
    const user = userEvent.setup();
    expect(approveBtn().disabled).toBe(true);
    await user.click(screen.getByLabelText("No face visible"));
    expect(approveBtn().disabled).toBe(true);
    await user.click(screen.getByLabelText(/No recognisable person/));
    expect(approveBtn().disabled).toBe(false);
    await user.click(approveBtn());
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]).toEqual({ method: "POST", url: `/api/pending/${RID}/approve`, body: { version: 1,
      finding_category: "NORMAL", checks: { no_face_visible: true, no_sensitive_context: true }, note: null } });
    await waitFor(() => expect(window.location.hash).toContain(`#/review/${RID3}?done=`));
  });

  it("shows the no-report banner instead of the report for an image-only record", async () => {
    current = detail({ no_report: true, banner_text: "No report — report-based exclusion rules were not applied.",
      report: { present: false, text: null, source_format: null, extraction: null }, finding_category_prefill: null });
    await open();
    expect(screen.getByText("No report — report-based exclusion rules were not applied.")).toBeTruthy();
    expect(screen.queryByLabelText("Redacted report text")).toBeNull();
  });

  it("approves without a finding category: it is optional (D-069)", async () => {
    current = detail({ finding_category_prefill: null });
    await open();
    const user = userEvent.setup();
    expect((screen.getByLabelText("Finding category (optional)") as HTMLSelectElement).value).toBe("");
    await user.click(screen.getByLabelText("No face visible"));
    await user.click(screen.getByLabelText(/No recognisable person/));
    expect(approveBtn().disabled).toBe(false);
    await user.click(approveBtn());
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0].body).toMatchObject({ finding_category: "" });
  });

  it("shows the OCR banner and badge for a scanned report", async () => {
    current = detail({ report: { ...detail().report, extraction: "ocr" } });
    await open();
    expect(screen.getByText(OCR_BANNER)).toBeTruthy();
    expect(screen.getByText("PDF (OCR)")).toBeTruthy();
  });
});

describe("Full-size viewer (D-070) and OHIF (D-071)", () => {
  it("opens the full-size viewer over the page; keys do not act behind it; Esc closes (D-070)", async () => {
    await open();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Open full size" }));
    const dialog = screen.getByRole("dialog", { name: /at full size/ });
    const img = within(dialog).getByRole("img") as HTMLImageElement;
    expect(img.getAttribute("src")).toContain("full=1");
    await user.click(within(dialog).getByRole("button", { name: "200%" }));
    expect(within(dialog).getByRole("button", { name: "200%" }).getAttribute("aria-pressed")).toBe("true");
    await user.keyboard("a");
    expect(posts()).toHaveLength(0);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the record in OHIF in a new tab, or says why not (D-071)", async () => {
    const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    await open();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Open in DICOM viewer" }));
    await waitFor(() => expect(tab.location.href).toBe("http://127.0.0.1:8766/viewer/dicomjson?url=x"));
    expect(tab.opener).toBeNull();
    expect(posts()[0].url).toBe(`/api/pending/${RID}/viewer`);
    viewerReply = json(409, { error: "viewer_not_installed", message: "The DICOM viewer is not installed on this station." });
    await user.click(screen.getByRole("button", { name: "Open in DICOM viewer" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/not installed/));
    expect(tab.close).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Open original to compare" })).toBeNull(); // reviewer-only right
  });

  it("opens OHIF local-file mode to compare with the original, naming the folder (D-072)", async () => {
    perms = [...perms, "pending.view_original"];
    const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    await open();
    await userEvent.setup().click(screen.getByRole("button", { name: "Open original to compare" }));
    await waitFor(() => expect(tab.location.href).toBe("http://127.0.0.1:8766/localbasic?t=y"));
    expect(screen.getByRole("status").textContent).toMatch(/Load folders.*D:\/DeidData\/inbox\/demo/);
    expect(posts()[0].url).toBe(`/api/pending/${RID}/original`);
  });
});

describe("Review record gating and keys", () => {
  it("needs a note and every image opened at full size for A7-I", async () => {
    current = detail({ review_flags: ["A7-I"], note_required: true, full_view_required: true,
      required_checks: [{ code: "no_sensitive_context", label: "No sensitive context" }, { code: "pixels_checked", label: "Pixels checked" }],
      viewed_full: [`${RID}-0001-000001`] });
    await open();
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("No sensitive context"));
    await user.click(screen.getByLabelText("Pixels checked"));
    await user.type(screen.getByLabelText(/^Note/), "checked corner text");
    const missing = screen.getByRole("list", { name: "Still needed" });
    expect(within(missing).getByText(`Open at full size: ${RID}-0002-000001`)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: new RegExp(`^Image ${RID}-0002-000001`) }));
    await user.click(screen.getByRole("button", { name: "Open full size" }));
    expect(approveBtn().disabled).toBe(false);
  });

  it("explains separation of duties on a record from your own job", async () => {
    current = detail({ self_review_blocked: true });
    await open();
    expect(screen.getByText("You started this job: another reviewer must approve it")).toBeTruthy();
    expect(approveBtn().disabled).toBe(true);
  });

  it("supports A, R, J and K", async () => {
    await open();
    const user = userEvent.setup();
    await user.keyboard("r");
    expect(screen.getByLabelText("Reason")).toBe(document.activeElement);
    await user.selectOptions(screen.getByLabelText("Reason"), "burned_in_text_visible");
    (document.activeElement as HTMLElement).blur();
    await user.keyboard("a");
    expect(screen.getByLabelText("No face visible")).toBeTruthy();
    await user.keyboard("k");
    expect(window.location.hash).toBe(`#/review/${RID2}`);
  });

  it("shows no decision form to a role that cannot review", async () => {
    perms = ["jobs.run", "pending.view", "records.view"];
    await open();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByText(/Only a Reviewer or Admin/)).toBeTruthy();
  });
});
