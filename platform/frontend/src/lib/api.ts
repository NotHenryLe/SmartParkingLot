/**
 * HTTP client for the platform API.
 *
 * One place that knows the base URL, one place that attaches the token, and one
 * place that refreshes it. A 401 triggers a single refresh attempt and a replay;
 * if that fails the session is cleared and the caller sees the error rather than
 * an infinite retry loop.
 */

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL ?? API_URL.replace(/^http/, "ws");

const ACCESS_KEY = "spl.access";
const REFRESH_KEY = "spl.refresh";
const USER_KEY = "spl.user";

export type Role = "admin" | "operator" | "viewer";

export interface SessionUser {
  id: number;
  username: string;
  role: Role;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const tokens = {
  access: () => (typeof window === "undefined" ? null : localStorage.getItem(ACCESS_KEY)),
  refresh: () => (typeof window === "undefined" ? null : localStorage.getItem(REFRESH_KEY)),
  user(): SessionUser | null {
    if (typeof window === "undefined") return null;
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as SessionUser) : null;
  },
  set(access: string, refresh: string, user?: SessionUser) {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
    if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

async function refreshTokens(): Promise<boolean> {
  const refresh = tokens.refresh();
  if (!refresh) return false;
  const response = await fetch(`${API_URL}/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!response.ok) return false;
  const data = await response.json();
  tokens.set(data.access_token, data.refresh_token);
  return true;
}

/** An access token with less life left than this is refreshed before it is sent. */
const EXPIRY_MARGIN_S = 60;

/** A JWT's `exp` claim, in seconds since the epoch, or null when it cannot be read. */
function expiresAt(token: string): number | null {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const { exp } = JSON.parse(atob(payload)) as { exp?: unknown };
    return typeof exp === "number" ? exp : null;
  } catch {
    return null;
  }
}

/**
 * The access token to send right now: the stored one, or a refreshed one when
 * it has expired, is about to, cannot be read, or `force` is set. For callers
 * outside `request`: a WebSocket, which authenticates once at the handshake,
 * and `requestBlob`, whose body must not be an error saved as a file.
 *
 * Resolves null when there is no session left to refresh, and rejects when the
 * refresh request itself fails, so a caller can tell "the session is over"
 * from "try again later".
 */
export async function freshAccessToken(force = false): Promise<string | null> {
  const access = tokens.access();
  const exp = access ? expiresAt(access) : null;
  if (!force && access && exp !== null && exp - Date.now() / 1000 > EXPIRY_MARGIN_S) {
    return access;
  }
  return (await refreshTokens()) ? tokens.access() : null;
}

/** No session is left to refresh: forget it and send the user to sign in again. */
function sessionExpired(): never {
  tokens.clear();
  if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    window.location.href = "/login";
  }
  throw new ApiError(401, "Session expired");
}

/** A failed response as an ApiError carrying the API's `detail`. */
async function errorFrom(response: Response): Promise<ApiError> {
  let detail = response.statusText;
  try {
    const body = await response.json();
    detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  } catch {
    /* a non-JSON error body is still an error; keep the status text */
  }
  return new ApiError(response.status, detail);
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  retry = true,
): Promise<T> {
  const headers = new Headers(init.headers);
  // A FormData body gets its multipart Content-Type, boundary included, from the browser.
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const access = tokens.access();
  if (access) headers.set("Authorization", `Bearer ${access}`);

  const response = await fetch(`${API_URL}${path}`, { ...init, headers });

  if (response.status === 401 && retry) {
    if (await refreshTokens()) return request<T>(path, init, false);
    sessionExpired();
  }

  if (!response.ok) throw await errorFrom(response);

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * GET a body that is not JSON - a CSV export, a camera frame - for the page to
 * turn into a download or an object URL. An error body must never get that
 * far, so a failed response rejects with the same ApiError as `request`. The
 * token comes from freshAccessToken, and a 401 on a token that looked valid
 * forces one refresh and one replay.
 */
async function requestBlob(path: string, retry = true): Promise<Blob> {
  const access = await freshAccessToken(!retry);
  if (!access) sessionExpired();

  const response = await fetch(`${API_URL}${path}`, {
    headers: { Authorization: `Bearer ${access}` },
  });

  if (response.status === 401 && retry) return requestBlob(path, false);
  if (!response.ok) throw await errorFrom(response);
  return response.blob();
}

export const api = {
  /** A GET. Pass TanStack Query's `signal`, so a superseded fetch is aborted. */
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  /** A multipart POST: no Content-Type is set, so the browser adds the boundary. */
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: "POST", body: form }),
  blob: (path: string) => requestBlob(path),
};

export async function login(username: string, password: string): Promise<SessionUser> {
  const response = await fetch(`${API_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) {
    throw new ApiError(response.status, "Invalid username or password");
  }
  const data = await response.json();
  tokens.set(data.access_token, data.refresh_token);
  const user = await api.get<SessionUser & { is_active: boolean }>("/api/v1/auth/me");
  tokens.set(data.access_token, data.refresh_token, {
    id: user.id,
    username: user.username,
    role: user.role,
  });
  return user;
}

/** FR-8.10 in the UI. The API enforces the same rule; this only hides controls. */
export function can(role: Role | undefined, required: Role): boolean {
  const rank: Record<Role, number> = { viewer: 0, operator: 1, admin: 2 };
  if (!role) return false;
  return rank[role] >= rank[required];
}

/** Query-string builder that drops empty values instead of sending "?from=". */
export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}
