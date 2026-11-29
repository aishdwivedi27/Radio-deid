// The one place that calls fetch (CLAUDE.md, Architecture: pages call the typed client only).
// Same-origin cookie session; every state-changing call carries the CSRF token (SPEC §7).

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly body: Record<string, unknown>;

  constructor(status: number, code: string, message: string, body: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

let csrfToken: string | null = null;
let fetchImpl: typeof fetch = (...args) => fetch(...args);
const expiredListeners = new Set<() => void>();

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function setFetch(impl: typeof fetch): void {
  fetchImpl = impl;
}

// Called when a signed-in call answers 401 (idle or absolute timeout, or signed out elsewhere).
export function onSessionExpired(listener: () => void): () => void {
  expiredListeners.add(listener);
  return () => expiredListeners.delete(listener);
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export interface RequestOptions {
  body?: unknown;
  raw?: BodyInit;
  contentType?: string;
  query?: Record<string, string | number | boolean | null | undefined>;
  // Login and setup answer 401/403 as part of their own flow; they must not trigger "session expired".
  quiet401?: boolean;
}

export function buildUrl(path: string, query?: RequestOptions["query"]): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function errorFrom(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  const code = typeof body.error === "string" ? body.error : `http_${response.status}`;
  const message = typeof body.message === "string" ? body.message : `Request failed (HTTP ${response.status}).`;
  return new ApiError(response.status, code, message, body);
}

export async function send(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = {};
  let body: BodyInit | undefined = opts.raw;
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  } else if (opts.contentType) {
    headers["Content-Type"] = opts.contentType;
  }
  if (UNSAFE.has(method) && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  const response = await fetchImpl(buildUrl(path, opts.query), {
    method,
    headers,
    body,
    credentials: "same-origin",
  });
  if (!response.ok) {
    const error = await errorFrom(response);
    if (response.status === 401 && !opts.quiet401) expiredListeners.forEach((fn) => fn());
    throw error;
  }
  return response;
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const response = await send(method, path, opts);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const get = <T>(path: string, query?: RequestOptions["query"]) => request<T>("GET", path, { query });
export const post = <T>(path: string, body: unknown = {}, opts: RequestOptions = {}) =>
  request<T>("POST", path, { ...opts, body });
export const put = <T>(path: string, body: unknown = {}) => request<T>("PUT", path, { body });

// Plain-text answers (CSV downloads shown on screen).
export async function getText(path: string): Promise<string> {
  return (await send("GET", path)).text();
}

// Multipart upload with progress. fetch has no upload progress, so this one call uses XMLHttpRequest with
// the same cookie session, CSRF header and error handling as send().
export function upload<T>(path: string, form: FormData, onProgress: (sent: number, total: number) => void): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    if (csrfToken) xhr.setRequestHeader("X-CSRF-Token", csrfToken);
    xhr.upload.onprogress = (e) => onProgress(e.loaded, e.lengthComputable ? e.total : 0);
    xhr.onerror = () => reject(new Error("The upload stopped. Check that the app is still running."));
    xhr.onload = () => {
      const body = parseBody(xhr.responseText);
      if (xhr.status >= 200 && xhr.status < 300) return resolve(body as T);
      if (xhr.status === 401) expiredListeners.forEach((fn) => fn());
      const code = typeof body.error === "string" ? body.error : `http_${xhr.status}`;
      const message = typeof body.message === "string" ? body.message : `Upload failed (HTTP ${xhr.status}).`;
      reject(new ApiError(xhr.status, code, message, body));
    };
    xhr.send(form);
  });
}

function parseBody(text: string): Record<string, unknown> {
  try {
    return JSON.parse(text) as Record<string, unknown>;
  } catch {
    return {};
  }
}
