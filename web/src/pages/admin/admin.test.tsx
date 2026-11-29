// Admin (SPEC §2, §7): a new user's temporary password is shown once; Custodian is never offered as a role;
// technical settings show the output folder read-only and the date mode locked.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../../app/App";
import { SessionProvider } from "../../app/session";
import { stubApi } from "../../test/stubApi";

const PERMS = ["users.manage", "settings.technical", "records.view", "breaches.manage"];
const user1 = (over = {}) => ({ id: "u_op", username: "operator1", roles: ["operator"], disabled: false, locked: true,
  must_change_password: false, is_consultant: false, created_at: "2026-11-01T00:00:00Z", ...over });
const SETTINGS = { input_roots: ["D:\\inbox"], sod_enabled: true, output_root: "C:\\deid\\output", ocr_enabled: true,
  ner_enabled: false, date_mode: "shift", date_mode_locked: true, retention_days: 30 };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const app = () => render(<SessionProvider><App /></SessionProvider>);

describe("Admin users", () => {
  it("creates a user and shows the temporary password once", async () => {
    const calls = stubApi("admin", PERMS, {
      "/api/users": [user1(), user1({ id: "u_c", username: "custodian1", roles: ["custodian"], locked: false })],
      "POST /api/users": () => [201, { user: user1({ id: "u_new", username: "reviewer2", roles: ["reviewer"] }), temporary_password: "Tmp-9x7Q-pass" }],
    });
    window.location.hash = "#/admin/users";
    app();
    const u = userEvent.setup();
    const form = (await screen.findByRole("heading", { name: "New user" })).closest("form") as HTMLElement;
    expect(within(form).queryByLabelText("custodian")).toBeNull();
    await u.type(within(form).getByLabelText("Username"), "reviewer2");
    await u.click(within(form).getByLabelText("reviewer"));
    await u.click(within(form).getByRole("button", { name: "Create user" }));
    expect(await screen.findByText("Tmp-9x7Q-pass")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ username: "reviewer2", roles: ["reviewer"], is_consultant: false });
    await u.click(screen.getByRole("button", { name: "I have noted it" }));
    await waitFor(() => expect(screen.queryByText("Tmp-9x7Q-pass")).toBeNull());
    expect(screen.getByText("(granted by a Custodian)")).toBeTruthy();
  });

  it("unlocks a locked user", async () => {
    const calls = stubApi("admin", PERMS, { "/api/users": [user1()], "POST /api/users/u_op/unlock": user1({ locked: false }) });
    window.location.hash = "#/admin";
    app();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Unlock operator1" }));
    expect(await screen.findByText("operator1 unlocked.")).toBeTruthy();
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/users/u_op/unlock")).toBe(true);
  });
});

describe("Admin settings", () => {
  it("shows the output folder read-only, the date mode locked, and saves input folders", async () => {
    const calls = stubApi("admin", PERMS, { "/api/settings": SETTINGS, "PUT /api/settings/input-roots": { input_roots: ["D:\\inbox", "E:\\usb"] } });
    window.location.hash = "#/admin/settings";
    app();
    const u = userEvent.setup();
    expect(await screen.findByText("C:\\deid\\output")).toBeTruthy();
    expect(screen.getByText(/locked while an ethics approval is active/)).toBeTruthy();
    const roots = screen.getByLabelText("Allowed input folders (one per line)");
    await u.type(roots, "{enter}E:\\usb");
    await u.click(screen.getByRole("button", { name: "Save input folders" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ input_roots: ["D:\\inbox", "E:\\usb"] }));
  });
});
