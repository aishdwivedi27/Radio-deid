// Records table and record detail (SPEC §5.4): the §5.4 columns, filters kept in the URL, pages, downloads,
// withdrawn records, the live consistency badge, versions and images labelled with their image_id.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RecordDetail, RecordPage } from "../../api/records";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { detail, FACETS, page, rec, RID, RID2 } from "./fixtures";

let urls: string[];
let list: RecordPage;
let one: RecordDetail;

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  urls = [];
  list = page([rec(RID), rec(RID2, { modalities: ["CR"], body_part: "LEG", n_images: 1, report_present: false, finding_category: null })]);
  one = detail();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    urls.push(url);
    const path = url.split("?")[0];
    if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: true, banner: "Pre-approval mode — synthetic data only." });
    if (path === "/api/auth/me") return json(200, { user_id: "u9", username: "auditor1", roles: ["auditor"], stage: "active", csrf_token: "c1", permissions: ["records.view", "audit.view"] });
    if (path === "/api/records/filters") return json(200, FACETS);
    if (path === "/api/records") return json(200, list);
    if (path === `/api/records/${RID}`) return json(200, one);
    return json(404, { error: "not_found", message: path });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const app = () => render(<SessionProvider><App /></SessionProvider>);

describe("Records table", () => {
  it("shows the SPEC 5.4 columns with labels for category and reviewer", async () => {
    window.location.hash = "#/records";
    app();
    await screen.findByRole("link", { name: RID });
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Preview", "Record ID", "Patient code", "Modality / body part", "Images", "Report",
      "Redactions", "Text masked", "Finding category", "Version", "Finalised", "Reviewer"]);
    const row = screen.getByRole("link", { name: RID }).closest("tr") as HTMLElement;
    expect(within(row).getByText("Nodule or mass")).toBeTruthy();
    expect(within(row).getByText("reviewer1")).toBeTruthy();
    expect(screen.getByText("2 finalised records")).toBeTruthy();
  });

  it("puts the filters in the URL and sends them to the API", async () => {
    window.location.hash = "#/records";
    app();
    const user = userEvent.setup();
    await screen.findByRole("link", { name: RID });
    await user.type(screen.getByLabelText("Record ID or Patient code"), "s9ea");
    await user.selectOptions(await screen.findByLabelText("Modality"), "CT");
    await user.selectOptions(screen.getByLabelText("Reviewer"), "u_d31e87e8");
    await user.click(screen.getByLabelText("Show withdrawn records"));
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(window.location.hash).toBe("#/records?q=S9EA&modality=CT&reviewer=u_d31e87e8&withdrawn=true"));
    await waitFor(() => expect(urls).toContain("/api/records?q=S9EA&modality=CT&reviewer=u_d31e87e8&withdrawn=true"));
  });

  it("pages through results and offers every download", async () => {
    list = page([rec(RID)], { total: 120, pages: 3, page: 2 });
    window.location.hash = "#/records?page=2";
    app();
    await screen.findByText("Page 2 of 3");
    await userEvent.setup().click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(window.location.hash).toBe("#/records?page=3"));
    const hrefs = screen.getAllByRole("link").map((a) => a.getAttribute("href")).filter((h) => h?.startsWith("/api/downloads/"));
    expect(hrefs).toEqual(["records", "images", "withdrawals"].flatMap((k) => ["csv", "jsonl", "json"].map((f) => `/api/downloads/${k}.${f}`)));
  });

  it("marks a withdrawn record instead of showing its preview", async () => {
    list = page([rec(RID, { withdrawn: true })]);
    window.location.hash = "#/records?withdrawn=true";
    app();
    await screen.findByRole("link", { name: RID });
    expect(screen.getByText("withdrawn")).toBeTruthy();
    expect(screen.getByLabelText("Show withdrawn records")).toHaveProperty("checked", true);
  });
});

describe("Record detail", () => {
  it("labels each image with the image_id of its image row", async () => {
    window.location.hash = `#/records/${RID}`;
    app();
    await screen.findByRole("heading", { name: `Record ${RID}` });
    const shown = screen.getAllByTestId("image-id").map((e) => e.textContent);
    expect(shown).toEqual(one.images.map((i) => i.image_id));
    const rows = screen.getByLabelText("Image rows as JSON lines").textContent ?? "";
    shown.forEach((id) => expect(rows).toContain(`"image_id":"${id}"`));
    expect(screen.getByLabelText("Redacted report text").textContent).toContain(`Record ID: ${RID}`);
    expect(screen.getByText(/v2/, { selector: "strong" })).toBeTruthy();
    expect(screen.getByText(/Consistent: C1–C8 pass/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /Withdraw for a de-identification defect/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Open in DICOM viewer" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Open original to compare" })).toBeNull(); // auditor
  });

  it("lets the Custodian withdraw a record for a defect, only under an open breach (D-061)", async () => {
    const posts: [string, unknown][] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.split("?")[0];
      if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: false, banner: null });
      if (path === "/api/auth/me") return json(200, { user_id: "u2", username: "custodian1", roles: ["custodian"], stage: "active", csrf_token: "c1", permissions: ["records.view", "records.withdraw", "breaches.manage"] });
      if (path === "/api/records/filters") return json(200, FACETS);
      if (path === `/api/records/${RID}`) return json(200, one);
      if (path === "/api/breaches") return json(200, { releases_paused: false, items: [
        { id: 3, state: "open" }, { id: 2, state: "closed" }] });
      if (path === `/api/records/${RID}/withdraw` && init?.method === "POST") {
        posts.push([path, JSON.parse(String(init.body))]);
        return json(200, { record_id: RID, status: "withdrawn", reason: "DEFECT", breach: "BR-3", rows_appended: 2 });
      }
      return json(404, { error: "not_found", message: path });
    }));
    const user = userEvent.setup();
    window.location.hash = `#/records/${RID}`;
    app();
    await screen.findByRole("heading", { name: /Withdraw for a de-identification defect/ });
    const button = screen.getByRole("button", { name: "Withdraw record" }) as HTMLButtonElement;
    const select = await screen.findByLabelText("Breach");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose…", "BR-3"]);
    await user.selectOptions(select, "3");
    await user.type(screen.getByLabelText("Your password"), "Synthetic-Pass-1!");
    expect(button.disabled).toBe(true);
    await user.click(screen.getByLabelText(/withdrawn for good/));
    await user.click(button);
    await screen.findByText(/Withdrawn under BR-3/);
    expect(posts).toEqual([[`/api/records/${RID}/withdraw`, { breach_id: 3, password: "Synthetic-Pass-1!" }]]);
  });

  it("shows a red badge with the findings", async () => {
    one = detail({ badge: { status: "red", checks: { C5: "fail", C8: "pass" }, findings: [{ check: "C5", message: "image file hash differs" }] } });
    window.location.hash = `#/records/${RID}`;
    app();
    expect(await screen.findByText(/image file hash differs/)).toBeTruthy();
    expect(screen.getByText(/Inconsistent/)).toBeTruthy();
  });

  it("shows a withdrawn record without its files", async () => {
    one = detail({ state: "withdrawn", report_text: null, record_json: null, preview_url: null,
      badge: { status: "withdrawn", checks: {}, findings: [] } });
    window.location.hash = `#/records/${RID}`;
    app();
    expect(await screen.findByText(/This record was withdrawn/)).toBeTruthy();
    expect(screen.queryByTestId("image-id")).toBeNull();
    expect(screen.queryByLabelText("Redacted report text")).toBeNull();
  });
});

describe("Record detail viewer buttons", () => {
  it("opens the approved files in OHIF and, for a Reviewer, the original to compare (D-072, D-073)", async () => {
    const posts: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.split("?")[0];
      if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: false, banner: null });
      if (path === "/api/auth/me") return json(200, { user_id: "u3", username: "reviewer1", roles: ["reviewer"], stage: "active", csrf_token: "c1", permissions: ["records.view", "pending.view_original"] });
      if (path === "/api/records/filters") return json(200, FACETS);
      if (path === `/api/records/${RID}`) return json(200, one);
      if (init?.method === "POST") posts.push(path);
      if (path === `/api/records/${RID}/viewer`) return json(200, { url: "http://127.0.0.1:8766/viewer/dicomjson?url=x" });
      if (path === `/api/records/${RID}/original`) return json(200, { url: "http://127.0.0.1:8766/localbasic?t=y", folder: "D:/DeidData/inbox/demo" });
      return json(404, { error: "not_found", message: path });
    }));
    const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    const user = userEvent.setup();
    window.location.hash = `#/records/${RID}`;
    app();
    await user.click(await screen.findByRole("button", { name: "Open in DICOM viewer" }));
    await waitFor(() => expect(tab.location.href).toBe("http://127.0.0.1:8766/viewer/dicomjson?url=x"));
    await user.click(screen.getByRole("button", { name: "Open original to compare" }));
    await waitFor(() => expect(tab.location.href).toBe("http://127.0.0.1:8766/localbasic?t=y"));
    expect(screen.getByRole("status").textContent).toMatch(/Load folders.*D:\/DeidData\/inbox\/demo/);
    expect(posts).toEqual([`/api/records/${RID}/viewer`, `/api/records/${RID}/original`]);
    vi.restoreAllMocks();
  });
});
