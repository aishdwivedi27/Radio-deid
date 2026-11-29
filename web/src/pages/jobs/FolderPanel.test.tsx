// New job, folder panel: allowed-roots hint and "Input drive not found" (SPEC §6.5, TR-ING-05; T34 screen part).
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FolderPanel } from "./FolderPanel";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let roots: unknown;
let start: () => Response;

beforeEach(() => {
  window.location.hash = "#/jobs/new";
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (url === "/api/jobs/roots" ? json(200, roots) : start())));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("FolderPanel", () => {
  it("lists the allowed roots and warns about a drive that is not connected", async () => {
    roots = [{ path: "D:\\inbox", connected: true }, { path: "E:\\usb", connected: false }];
    render(<FolderPanel />);
    expect(await screen.findByText(/Allowed input folders: D:\\inbox; E:\\usb/)).toBeTruthy();
    expect(screen.getByText(/Input drive not found: E:\\usb/)).toBeTruthy();
  });

  it("shows the server's message when the drive is missing at job start", async () => {
    roots = [{ path: "E:\\usb", connected: true }];
    start = () => json(409, { error: "input_drive_missing", message: "Input drive not found — connect the approved drive." });
    render(<FolderPanel />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Folder path"), "E:\\usb\\day1");
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Input drive not found — connect the approved drive.");
  });

  it("opens the job page after a folder job starts", async () => {
    roots = [{ path: "D:\\inbox", connected: true }];
    start = () => json(202, { job_id: "J20261129-101500-ab12", status: "queued", source_kind: "folder" });
    render(<FolderPanel />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Folder path"), "D:\\inbox");
    await user.click(screen.getByRole("button", { name: "Run" }));
    await vi.waitFor(() => expect(window.location.hash).toBe("#/jobs/J20261129-101500-ab12"));
  });
});
