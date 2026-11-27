import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, buildUrl, get, onSessionExpired, post, request, setCsrfToken, setFetch } from "./http";

function fakeFetch(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch & {
    mock: { calls: [string, RequestInit][] };
  };
}

afterEach(() => {
  setCsrfToken(null);
  setFetch((...args) => fetch(...args));
});

describe("http client", () => {
  it("sends the CSRF token on POST but not on GET", async () => {
    const f = fakeFetch(200, { ok: true });
    setFetch(f);
    setCsrfToken("tok-1");
    await post("/api/x", { a: 1 });
    await get("/api/y");
    const [, postInit] = f.mock.calls[0];
    const [, getInit] = f.mock.calls[1];
    expect((postInit.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok-1");
    expect((postInit.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    expect(postInit.body).toBe('{"a":1}');
    expect((getInit.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
    expect(postInit.credentials).toBe("same-origin");
  });

  it("turns error JSON into ApiError with the server code and message", async () => {
    setFetch(fakeFetch(423, { error: "locked", message: "Locked." }));
    const err = await get("/api/z").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(423);
    expect((err as ApiError).code).toBe("locked");
    expect((err as ApiError).message).toBe("Locked.");
  });

  it("announces an expired session on 401 unless the call is quiet", async () => {
    setFetch(fakeFetch(401, { error: "unauthenticated", message: "Sign in required." }));
    const seen = vi.fn();
    const stop = onSessionExpired(seen);
    await get("/api/a").catch(() => undefined);
    await request("GET", "/api/b", { quiet401: true }).catch(() => undefined);
    stop();
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("builds query strings and drops empty values", () => {
    expect(buildUrl("/api/records", { modality: "CR", q: "", page: 2, x: null })).toBe("/api/records?modality=CR&page=2");
    expect(buildUrl("/api/records")).toBe("/api/records");
  });
});
