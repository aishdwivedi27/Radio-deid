import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SessionProvider } from "./session";

type Handler = (init: RequestInit) => { status?: number; body: unknown };
let routes: Record<string, Handler>;

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const STATUS = { setup_required: false, setup_step: "done", preapproval: true, banner: "Pre-approval mode — synthetic data only." };
const ME = {
  user_id: "u1", username: "operator1", roles: ["operator"], stage: "active", csrf_token: "c1",
  permissions: ["jobs.run", "pending.view", "records.view"],
};
const DASH = {
  counts: { awaiting_review: 4, auto_qa_failed: 0, rejected: 1, finalised_today: 3 },
  running_job: null, recent_jobs: [], breaches: null, licence_expiries: null,
};

beforeEach(() => {
  window.location.hash = "#/";
  routes = {
    "GET /api/status": () => ({ body: STATUS }),
    "GET /api/auth/me": () => ({ status: 401, body: { error: "unauthenticated", message: "Sign in required." } }),
    "GET /api/dashboard": () => ({ body: DASH }),
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.split("?")[0]}`;
    const handler = routes[key];
    if (!handler) return json(404, { error: "not_found", message: key });
    const { status = 200, body } = handler(init);
    return json(status, body);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const renderApp = () => render(<SessionProvider><App /></SessionProvider>);

describe("App", () => {
  it("shows first-run setup while setup is required", async () => {
    routes["GET /api/status"] = () => ({ body: { ...STATUS, setup_required: true, setup_step: "admin" } });
    routes["GET /api/setup"] = () => ({ body: { complete: false, next_step: "admin" } });
    renderApp();
    expect(await screen.findByRole("heading", { name: "First-run setup" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Create the Admin" })).toBeTruthy();
    expect(screen.getByText("Pre-approval mode — synthetic data only.")).toBeTruthy();
  });

  it("shows the locked-account message from a 423", async () => {
    routes["POST /api/auth/login"] = () => ({ status: 423, body: { error: "locked", message: "Locked." } });
    renderApp();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Username"), "operator1");
    await user.type(screen.getByLabelText("Password"), "Wrong-Pass-1!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/locked after 5 failed attempts/)).toBeTruthy();
  });

  it("signs in and shows the dashboard with the banner and role navigation", async () => {
    let signedIn = false;
    routes["POST /api/auth/login"] = () => {
      signedIn = true;
      return { body: { stage: "active", csrf_token: "c1" } };
    };
    routes["GET /api/auth/me"] = () => (signedIn ? { body: ME } : { status: 401, body: { error: "unauthenticated" } });
    renderApp();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Username"), "operator1");
    await user.type(screen.getByLabelText("Password"), "Synthetic-Demo-2026!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeTruthy();
    expect(screen.getByText("Pre-approval mode — synthetic data only.")).toBeTruthy();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(nav.textContent).toContain("New job");
    expect(nav.textContent).not.toContain("Admin");
    await waitFor(() => expect(screen.getByText("Awaiting review").previousSibling?.textContent).toBe("4"));
  });

  it("asks for a new password after a temporary one", async () => {
    routes["GET /api/auth/me"] = () => ({ body: { ...ME, stage: "password_change", permissions: [] } });
    renderApp();
    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeTruthy();
  });

  it("shows the expired-session message when a signed-in call answers 401", async () => {
    routes["GET /api/auth/me"] = () => ({ body: ME });
    routes["GET /api/dashboard"] = () => ({ status: 401, body: { error: "unauthenticated", message: "Sign in required." } });
    renderApp();
    expect(await screen.findByText(/Your session has ended/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  });

  it("refuses a screen the role cannot open", async () => {
    routes["GET /api/auth/me"] = () => ({ body: ME });
    window.location.hash = "#/admin/users";
    renderApp();
    expect(await screen.findByRole("heading", { name: "Not available for your role" })).toBeTruthy();
  });
});
