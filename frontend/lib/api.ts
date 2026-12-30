import type { ApiErrorBody, Locale } from "@/types/api";

export class ApiClientError extends Error {
  status: number;
  code: string;
  meta?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, meta?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.meta = meta;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match && match[1] ? decodeURIComponent(match[1]) : null;
}

let refreshing: Promise<boolean> | null = null;

function refreshStaffSession(): Promise<boolean> {
  const csrf = readCookie("tandyr_staff_csrf");
  if (!csrf) return Promise.resolve(false);
  refreshing ??= fetch("/api/v1/auth/refresh", {
    method: "POST",
    headers: { "X-CSRF-Token": csrf },
    credentials: "include",
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiClientError) {
    return err.message.startsWith("errors.") ? err.code : err.message;
  }
  return err instanceof Error ? err.message : String(err);
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { locale?: Locale } = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const locale = options.locale || (typeof document !== "undefined" ? document.documentElement.lang : "");
  if (locale) {
    headers.set("Accept-Language", locale);
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrfCookieName = path.startsWith("/v1/customer")
      ? "tandyr_cust_csrf"
      : "tandyr_staff_csrf";
    const csrf = readCookie(csrfCookieName);
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const send = () => fetch(`/api${path}`, { ...options, method, headers, credentials: "include" });
  let response = await send();
  if (
    response.status === 401 &&
    !path.startsWith("/v1/customer") &&
    path !== "/v1/auth/login" &&
    (await refreshStaffSession())
  ) {
    response = await send();
  }

  if (!response.ok) {
    let body: ApiErrorBody = {};
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      body = {};
    }
    throw new ApiClientError(
      response.status,
      body.code || "REQUEST_FAILED",
      body.errors?.length
        ? `${body.detail || "Validation error"}: ${body.errors.map((e) => `${e.loc.slice(1).join(".")} ${e.msg}`).join("; ")}`
        : body.detail || `HTTP ${response.status}`,
      body.meta
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function formatMoneyKzt(raw: string): string {
  const num = Number(raw);
  if (Number.isNaN(num)) return raw;
  return new Intl.NumberFormat("ru-KZ", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(num);
}

export function localDate(offsetDays = 0, timeZone = "Asia/Almaty"): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

export function fmtQty(raw: string | null | undefined): string {
  if (raw == null) return "—";
  const n = Number(raw);
  return Number.isNaN(n) ? raw : String(n);
}
