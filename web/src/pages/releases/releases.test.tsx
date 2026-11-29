// Releases (SPEC §13.3): a failed gate shows the G1-G11 checklist and packages nothing; a passed gate opens
// the release; the list links to the detail and the zip.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { stubApi } from "../../test/stubApi";

const PERMS = ["records.view", "releases.create", "records.review", "pending.view"];
const LICENSEES = { items: [{ id: "LIC-01", legal_name: "Demo Research Lab", type: "licensee", channel: "direct" }], reminders: [] };
const GATE = ["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11"].map((check) => ({
  check, result: check === "G6" ? "fail" : check === "G5" ? "n/a" : "pass", reason: check === "G6" ? "CT has no passed test" : "",
}));
const RELEASE = {
  release_id: "R0123456789AB", export_type: "release", licensee_id: "LIC-01", channel: "direct", state: "complete",
  record_count: 3, image_count: 22, zip_sha256: "ab".repeat(32), created_by: "u1", created_at: "2026-11-29T10:00:00Z",
  completed_at: "2026-11-29T10:00:05Z", failure: null,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const app = () => render(<SessionProvider><App /></SessionProvider>);

describe("New release", () => {
  it("shows the gate checklist when the gate fails and stays on the page", async () => {
    const calls = stubApi("reviewer", PERMS, {
      "/api/licensees": LICENSEES,
      "POST /api/releases": () => [409, { error: "gate_failed", message: "Gate failed: G6", gate: GATE,
        counts: { records: 3, small_group_suppressed: 1, withdrawn_excluded: 0 } }],
    });
    window.location.hash = "#/releases/new";
    app();
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Licensee"), "LIC-01");
    await user.type(screen.getByLabelText("modality"), "CT");
    await user.click(screen.getByRole("button", { name: "Run gate and package" }));
    expect(await screen.findByText("The gate stopped this release. Nothing was packaged.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /1 check failed/ })).toBeTruthy();
    expect(screen.getByText("CT has no passed test")).toBeTruthy();
    expect(screen.getAllByRole("listitem").filter((li) => /^G\d+/.test(li.textContent ?? ""))).toHaveLength(11);
    expect(screen.getByText(/withheld as small groups: 1/)).toBeTruthy();
    const sent = calls.find((c) => c.method === "POST");
    expect(sent?.body).toEqual({ export_type: "release", licensee_id: "LIC-01", filter: { modality: "CT" } });
    expect(window.location.hash).toBe("#/releases/new");
  });

  it("sends a re-identification sample with modality and size, then opens the release", async () => {
    const calls = stubApi("reviewer", PERMS, {
      "/api/licensees": LICENSEES,
      "POST /api/releases": () => [201, { release_id: RELEASE.release_id, state: "complete", zip_sha256: RELEASE.zip_sha256 }],
      [`/api/releases/${RELEASE.release_id}`]: { ...RELEASE, gate: GATE, manifest: { files: 1 }, cohort_filter: {}, records: [{ record_id: "S9EA66D9DB208", version: 1 }] },
    });
    window.location.hash = "#/releases/new";
    app();
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Export type"), "reid_sample");
    await user.selectOptions(screen.getByLabelText("Licensee"), "LIC-01");
    await user.type(screen.getByLabelText("Modality (e.g. CT)"), "ct");
    await user.click(screen.getByRole("button", { name: "Run gate and package" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/releases/${RELEASE.release_id}`));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ export_type: "reid_sample", licensee_id: "LIC-01", modality: "CT", sample_size: 50 });
    expect(await screen.findByRole("link", { name: "S9EA66D9DB208" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Download package" }).getAttribute("href")).toBe(`/api/releases/${RELEASE.release_id}/download`);
  });
});

describe("Releases list", () => {
  it("links each release to its detail and its zip", async () => {
    stubApi("admin", PERMS, { "/api/releases": [RELEASE] });
    window.location.hash = "#/releases";
    app();
    const link = await screen.findByRole("link", { name: RELEASE.release_id });
    expect(link.getAttribute("href")).toBe(`#/releases/${RELEASE.release_id}`);
    expect(screen.getByRole("link", { name: `Download ${RELEASE.release_id}` }).getAttribute("href")).toBe(`/api/releases/${RELEASE.release_id}/download`);
  });
});
