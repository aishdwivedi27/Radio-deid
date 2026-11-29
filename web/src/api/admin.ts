// Admin: users and technical settings (SPEC §2, §7). Custodian: key fingerprint, backup, rotation (CR-01).
import { get, post, put } from "./http";

export const ROLES = ["admin", "custodian", "operator", "reviewer", "auditor"] as const;
// The Admin assigns every role except Custodian, which only an existing Custodian grants (SPEC §2).
export const ADMIN_ROLES = ["admin", "operator", "reviewer", "auditor"] as const;

export interface UserRow {
  id: string;
  username: string;
  roles: string[];
  disabled: boolean;
  locked: boolean;
  must_change_password: boolean;
  is_consultant: boolean;
  created_at: string;
}

export interface TechSettings {
  input_roots: string[];
  sod_enabled: boolean;
  output_root: string;
  ocr_enabled: boolean;
  ner_enabled: boolean;
  date_mode: string;
  date_mode_locked: boolean;
  retention_days: number;
}

export const listUsers = () => get<UserRow[]>("/api/users");
export const createUser = (username: string, roles: string[], is_consultant: boolean) =>
  post<{ user: UserRow; temporary_password: string }>("/api/users", { username, roles, is_consultant });
export const setRoles = (id: string, roles: string[]) => put<UserRow>(`/api/users/${id}/roles`, { roles });
export const setDisabled = (id: string, disabled: boolean) =>
  post<UserRow>(`/api/users/${id}/${disabled ? "disable" : "enable"}`);
export const unlockUser = (id: string) => post<UserRow>(`/api/users/${id}/unlock`);
export const resetPassword = (id: string) => post<{ temporary_password: string }>(`/api/users/${id}/reset-password`);

export const getSettings = () => get<TechSettings>("/api/settings");
export const putInputRoots = (input_roots: string[]) =>
  put<{ input_roots: string[] }>("/api/settings/input-roots", { input_roots });
export const putSod = (enabled: boolean) => put<{ sod_enabled: boolean }>("/api/settings/separation-of-duties", { enabled });
export const putProcessing = (ocr_enabled: boolean, ner_enabled: boolean) =>
  put<{ ocr_enabled: boolean; ner_enabled: boolean }>("/api/settings/processing", { ocr_enabled, ner_enabled });
export const putRetention = (retention_days: number) =>
  put<{ retention_days: number }>("/api/settings/retention", { retention_days });

export const getFingerprint = () => get<{ key_fingerprint: string }>("/api/key/fingerprint");
export const backupKey = (password: string) => post<object>("/api/key/backup", { password });
export const rotateKey = (password: string, confirm: string) => post<object>("/api/key/rotate", { password, confirm });
