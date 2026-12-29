import { useAuthStore, isTokenExpired } from "../store/AuthStore";

export class NetworkError extends Error {}

/**
 * Where the API is. A production build calls /api on its own address, where the web server passes it on.
 * Set VITE_API_URL while building when the API has another address.
 */
export const BASE_URL = (import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "/api")).replace(/\/+$/, "");

/**
 * Centralized HTTP client for the RecruitO backend.
 * Attaches the JWT from the auth store, JSON-encodes bodies, and normalizes
 * errors so callers can catch a single Error with a readable message.
 */
async function request<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    headers?: Record<string, string>;
    formData?: FormData;
  } = {}
): Promise<T> {
  const { token, logout } = useAuthStore.getState();

  // A stale/expired token must NOT block public requests such as /login or
  // /signup: clear it from the store and proceed without an Authorization
  // header. If the endpoint requires auth, the server will respond 401 and the
  // handler below surfaces the session-expired message.
  let activeToken: string | null = token;
  if (isTokenExpired(token)) {
    logout();
    activeToken = null;
  }

  const headers: Record<string, string> = {
    ...options.headers,
  };

  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  if (activeToken) {
    headers["Authorization"] = `Bearer ${activeToken}`;
  }

  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      signal: path === "/chat" || path.startsWith("/chat/") ? AbortSignal.timeout(75_000) : undefined,
      method: options.method || (options.body !== undefined || options.formData ? "POST" : "GET"),
      headers,
      body,
    });
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new NetworkError(import.meta.env.DEV
      ? `Could not reach the backend at ${BASE_URL} for ${path}: ${reason}`
      : "The server could not be reached. Check your internet connection and try again.");
  }

  if (res.status === 204) {
    return undefined as T;
  }

  // Token rejected by the server -> session is invalid.
  if (res.status === 401) {
    logout();
    throw new Error("Your session has expired. Please sign in again.");
  }

  const raw = await res.text();
  let data: unknown = null;
  if (raw) {
    try {
      data = JSON.parse(raw);
    } catch {
      data = raw;
    }
  }

  if (!res.ok) {
    const body =
      data && typeof data === "object" ? (data as Record<string, unknown>) : null;
    const detail = body?.detail;
    const detailMessages = Array.isArray(detail)
      ? detail
          .map((item: unknown) => {
            const entry = item as { msg?: unknown };
            return typeof entry.msg === "string" ? entry.msg : "";
          })
          .filter(Boolean)
          .join("; ")
      : "";
    const message =
      typeof detail === "string"
        ? detail
        : detailMessages ||
          (typeof body?.message === "string"
            ? body.message
            : typeof data === "string" && data.trim()
            ? data.trim()
            : `Request failed (${res.status})`);
    const err = new Error(message) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }

  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>(path, { method: "POST", body, headers }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, formData: FormData) =>
    request<T>(path, { method: "POST", formData }),
};
