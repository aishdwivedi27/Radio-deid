// Test helper: answers the session endpoints for one role and the page endpoints from a table, and records
// every call (method, path, body) so a test can check what the screen sent.
import { vi } from "vitest";

export interface Call {
  method: string;
  url: string;
  path: string;
  body: unknown;
}

export type Handler = (call: Call) => [number, unknown];

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export function stubApi(role: string, permissions: string[], routes: Record<string, Handler | unknown>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.split("?")[0];
    let body: unknown = init.body;
    if (typeof body === "string") { try { body = JSON.parse(body); } catch { /* raw text */ } }
    const call = { method, url, path, body };
    calls.push(call);
    if (path === "/api/status") return json(200, { setup_required: false, setup_step: "done", preapproval: true, banner: "Pre-approval mode — synthetic data only." });
    if (path === "/api/auth/me") return json(200, { user_id: "u1", username: `${role}1`, roles: [role], stage: "active", csrf_token: "c1", permissions });
    const hit = routes[`${method} ${path}`] ?? (method === "GET" ? routes[path] : undefined);
    if (hit === undefined) return json(404, { error: "not_found", message: path });
    if (typeof hit === "function") {
      const [status, out] = (hit as Handler)(call);
      return json(status, out);
    }
    return json(200, hit);
  }));
  return calls;
}
