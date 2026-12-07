// Governance and audit (SPEC §4, §8, §13): sections follow the role, list files are sent as they are and only
// counts come back, only the Custodian may pause releases, free-text fields warn against identifiers, and the
// audit log shows the chain status and keeps filters in the URL.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { stubApi } from "../../test/stubApi";

const CUSTODIAN = ["ethics.configure", "lists.import", "licensees.manage", "reid.record", "key.manage", "custodian.grant",
  "breaches.manage", "audit.view", "records.view", "exclusions.view"];
const ADMIN = ["users.manage", "settings.technical", "breaches.manage", "records.view"];
const BREACH = { id: 4, discovered_at: "2026-11-29T08:00:00Z", description: "Package sent to wrong licensee", ec_notified_at: null,
  statutory_notes: "", closed_at: null, affected: { release_ids: ["R0123456789AB"] }, state: "open", hours_left: 61.6,
  overdue: false, releases_paused: false };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const app = () => render(<SessionProvider><App /></SessionProvider>);

describe("Governance sections", () => {
  it("imports a list file as raw CSV and shows only counts", async () => {
    const calls = stubApi("custodian", CUSTODIAN, {
      "/api/lists": { versions: [], last_import: { STAFF_VIP: null, MEDICO_LEGAL: null, CONSENT: null } },
      "POST /api/lists/STAFF_VIP": { list_version: 7, withdrawn: 2 },
    });
    window.location.hash = "#/custodian/lists";
    app();
    const u = userEvent.setup();
    const file = new File(["uhid\nDEMO-0001\n"], "staff.csv", { type: "text/csv" });
    await u.upload(await screen.findByLabelText("CSV file"), file);
    expect(screen.queryByRole("option", { name: "Opt-out" })).toBeNull(); // CR-02: kept outside the app
    await u.click(screen.getByRole("button", { name: "Import" }));
    expect(await screen.findByText("Staff / VIP list imported as version 7; 2 records withdrawn.")).toBeTruthy();
    const sent = calls.find((c) => c.method === "POST");
    expect(sent?.path).toBe("/api/lists/STAFF_VIP");
    expect(sent?.body).toBe(file);
    expect(screen.queryByText(/DEMO-0001/)).toBeNull();
    for (const s of ["Ethics", "Patient lists", "Licensees", "Re-identification tests", "Breach log", "Key"]) {
      expect(screen.getByRole("link", { name: s })).toBeTruthy();
    }
  });

  it("shows the Admin only the breach log, without the pause button", async () => {
    stubApi("admin", ADMIN, { "/api/breaches": { items: [BREACH], releases_paused: false } });
    window.location.hash = "#/custodian";
    app();
    expect(await screen.findByText(/62 h left to notify the EC/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Pause releases" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Ethics" })).toBeNull();
    expect(screen.getByText(/Do not type patient names/)).toBeTruthy();
  });

  it("lets the Custodian pause releases for an open breach", async () => {
    const calls = stubApi("custodian", CUSTODIAN, {
      "/api/breaches": { items: [BREACH], releases_paused: false },
      "POST /api/breaches/4/pause": { ...BREACH, releases_paused: true },
    });
    window.location.hash = "#/custodian/breaches";
    app();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pause releases" }));
    expect(await screen.findByText("Releases paused.")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ paused: true });
  });

  it("enables key rotation only after ROTATE and the password are typed", async () => {
    stubApi("custodian", CUSTODIAN, { "/api/key/fingerprint": { key_fingerprint: "3f2a9c" },
      "POST /api/key/rotate": () => [501, { error: "not_available", message: "Key rotation is not available yet." }] });
    window.location.hash = "#/custodian/key";
    app();
    const u = userEvent.setup();
    expect(await screen.findByText("3f2a9c")).toBeTruthy();
    const btn = screen.getByRole("button", { name: "Rotate key" });
    await u.type(screen.getByLabelText("Type ROTATE to confirm"), "ROTATE");
    expect((btn as HTMLButtonElement).disabled).toBe(true);
    await u.type(screen.getAllByLabelText("Your password").at(-1)!, "Demo-Pass-2026!");
    await u.click(btn);
    expect(await screen.findByText("Key rotation is not available yet.")).toBeTruthy();
  });

  it("offers key and station backup only with a matching 12+ character passphrase and the password", async () => {
    stubApi("custodian", CUSTODIAN, { "/api/key/fingerprint": { key_fingerprint: "3f2a9c" } });
    window.location.hash = "#/custodian/key";
    app();
    const u = userEvent.setup();
    expect(await screen.findByRole("heading", { name: "Back up the key" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Back up the station" })).toBeTruthy();
    const btn = screen.getByRole("button", { name: "Back up key" }) as HTMLButtonElement;
    const [phrase] = screen.getAllByLabelText("Backup passphrase (12 or more characters)");
    const [again] = screen.getAllByLabelText("Type the passphrase again");
    await u.type(screen.getAllByLabelText("Your password")[0], "Demo-Pass-2026!");
    await u.type(phrase, "Synthetic phrase 2026");
    await u.type(again, "Synthetic phrase 2025");
    expect(screen.getByText("The two passphrases are different.")).toBeTruthy();
    expect(btn.disabled).toBe(true);
    await u.clear(again);
    await u.type(again, "Synthetic phrase 2026");
    expect(btn.disabled).toBe(false);
  });
});

// CR-02 (D-065): the approval letter stays on paper; the form takes only the declaration, reference and date.
describe("Ethics approval by attestation", () => {
  it("records an ethics approval by attestation: declaration, reference, date and password only", async () => {
    const declaration = "I have read the ethics committee approval letter. The approval is in force and the letter is held on file at the centre as a hard copy.";
    const typed = "Demo-Pass-2026!"; // pragma: allowlist secret
    const calls = stubApi("custodian", CUSTODIAN, {
      "/api/ethics/approval": { preapproval: true, attestation: declaration, active: null, history: [], usage: { studies: 0, images: 0 } },
      "/api/settings/release": { k_min: 5, review_mode: "every_record" },
      "POST /api/ethics/approval": { approval_id: 3, preapproval: false },
    });
    window.location.hash = "#/custodian/ethics";
    app();
    const u = userEvent.setup();
    const btn = await screen.findByRole("button", { name: "Sign and record approval" }) as HTMLButtonElement;
    await u.type(screen.getByLabelText("Approval reference number"), " EC-DEMO-7 ");
    await u.type(screen.getByLabelText("Approval date"), "2026-11-20");
    await u.type(screen.getByLabelText("Your password (typed again to sign)"), typed);
    expect(btn.disabled).toBe(true); // the declaration is not ticked yet
    await u.click(screen.getByLabelText(declaration));
    expect(btn.disabled).toBe(false);
    for (const gone of ["Expiry date", "Ethics committee", "Cohort cap", /Opt-out window/]) {
      expect(screen.queryByLabelText(gone)).toBeNull();
    }
    await u.click(btn);
    expect(await screen.findByText("Approval recorded (#3). Pre-approval mode is off.")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      attested: true, approval_ref: "EC-DEMO-7", approval_date: "2026-11-20", password: typed,
    });
  });
});

describe("Audit log", () => {
  it("shows the chain status, keeps filters in the URL and links the CSV export", async () => {
    const calls = stubApi("auditor", ["audit.view", "records.view"], {
      "/api/audit/verify": { ok: true, checked: 412, first_bad_id: null },
      "/api/audit": [{ id: 412, ts: "2026-11-29T09:00:00Z", user_id: "u1", username: "reviewer1", action: "record.approved",
        target_type: "record", target_id: "S9EA66D9DB208", details_json: "{}", prev_hash: "a".repeat(64), hash: "b".repeat(64) }],
    });
    window.location.hash = "#/audit";
    app();
    const u = userEvent.setup();
    expect(await screen.findByText("Hash chain verified: 412 events, no break.")).toBeTruthy();
    expect(await screen.findByText("record.approved")).toBeTruthy();
    await u.type(screen.getByLabelText("Action"), "record.approved");
    await u.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(window.location.hash).toBe("#/audit?action=record.approved"));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/audit?action=record.approved&limit=100&offset=0")).toBe(true));
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toBe("/api/audit/export.csv?action=record.approved");
    expect(screen.getByRole("link", { name: "Download report (zip)" }).getAttribute("href")).toMatch(/^\/api\/reports\/ec-annual\?from=\d{4}-\d\d-\d\d&to=/);
  });
});
