// Seed the throwaway station started by tools/e2e_serve.py: first-run setup (Admin, Custodian, key), then the
// Admin creates the operator, reviewer and auditor, who each replace their temporary password.
import { request, type APIRequestContext, type FullConfig } from "@playwright/test";
import { PASSWORD, USERS } from "./helpers";

async function client(base: string): Promise<APIRequestContext> {
  return request.newContext({ baseURL: base, extraHTTPHeaders: { Origin: base } });
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- seed responses are read for one field each
async function ok(res: Awaited<ReturnType<APIRequestContext["get"]>>, what: string): Promise<any> {
  if (!res.ok()) throw new Error(`${what}: ${res.status()} ${await res.text()}`);
  return res.json();
}

async function signIn(base: string, username: string, password: string) {
  const c = await client(base);
  const me = await ok(await c.post("/api/auth/login", { data: { username, password } }), `login ${username}`);
  return { c, csrf: me.csrf_token as string };
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  const base = config.projects[0].use.baseURL as string;
  const s = await client(base);
  await ok(await s.post("/api/setup/admin", { data: { username: USERS.admin, password: PASSWORD } }), "setup admin");
  await ok(await s.post("/api/setup/custodian", { data: { username: USERS.custodian, password: PASSWORD, attest_not_consultant: true } }), "setup custodian");
  await ok(await s.post("/api/setup/key"), "setup key");

  const admin = await signIn(base, USERS.admin, PASSWORD);
  for (const role of ["operator", "reviewer", "auditor"] as const) {
    const made = await ok(await admin.c.post("/api/users", { data: { username: USERS[role], roles: [role] }, headers: { "X-CSRF-Token": admin.csrf } }), `create ${role}`);
    const u = await signIn(base, USERS[role], made.temporary_password);
    await ok(await u.c.post("/api/auth/password", { data: { current_password: made.temporary_password, new_password: PASSWORD }, headers: { "X-CSRF-Token": u.csrf } }), `password ${role}`);
  }
}
