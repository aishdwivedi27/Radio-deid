// First-run setup (SPEC §7, §15.5): Admin, then Custodian (a different person), then the key.
import { request } from "./http";

export type SetupStep = "admin" | "custodian" | "key" | "done";

export interface SetupState {
  complete: boolean;
  next_step: SetupStep;
}

export interface Account {
  username: string;
  password: string;
  attest_not_consultant?: boolean;
}

export const getSetup = () => request<SetupState>("GET", "/api/setup", { quiet401: true });

export const createAccount = (role: "admin" | "custodian", account: Account) =>
  request<{ user_id: string; next_step: SetupStep }>("POST", `/api/setup/${role}`, {
    body: account,
    quiet401: true,
  });

export const createKey = () =>
  request<{ key_fingerprint: string; complete: boolean; preapproval: boolean }>("POST", "/api/setup/key", {
    body: {},
    quiet401: true,
  });
