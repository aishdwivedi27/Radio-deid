// Sign-in, password change and the current session (SPEC §7, CR-01: no second factor).
import { get, post, request } from "./http";

export type Stage = "active" | "password_change";

export interface SessionStep {
  stage: Stage;
  csrf_token: string;
}

export interface Me {
  user_id: string;
  username: string;
  roles: string[];
  stage: Stage;
  csrf_token: string;
  permissions: string[];
}

export const login = (username: string, password: string) =>
  request<SessionStep>("POST", "/api/auth/login", { body: { username, password }, quiet401: true });

export const changePassword = (current_password: string, new_password: string) =>
  post<SessionStep>("/api/auth/password", { current_password, new_password });

export const logout = () => post<{ ok: boolean }>("/api/auth/logout");

export const getMe = () => request<Me>("GET", "/api/auth/me", { quiet401: true });

export const getMeChecked = () => get<Me>("/api/auth/me");
