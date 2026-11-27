import { describe, expect, it } from "vitest";
import { matchPath, parseHash } from "./router";

describe("router", () => {
  it("parses the hash path and query", () => {
    const loc = parseHash("#/records?modality=CR&page=2");
    expect(loc.path).toBe("/records");
    expect(loc.query.get("modality")).toBe("CR");
    expect(parseHash("").path).toBe("/");
  });

  it("matches patterns with parameters", () => {
    expect(matchPath("/review/:rid", "/review/S7DB2DCB7C0A0")).toEqual({ rid: "S7DB2DCB7C0A0" });
    expect(matchPath("/review/:rid", "/review")).toBeNull();
    expect(matchPath("/", "/")).toEqual({});
    expect(matchPath("/jobs/new", "/jobs/J1")).toBeNull();
  });
});
