import type {
  ApiErrorBody,
  BackendApiMeta,
  BackendEnvelope,
  BackendErrorBody,
} from "@/types/api";

const DEFAULT_API_ORIGIN = "http://127.0.0.1:8000";
const DEFAULT_TIMEOUT_MS = 10_000;
const PENDING_IDEMPOTENCY_STORAGE_KEY = "cha-bagan-pending-idempotency-keys";

export function getBackendOrigin(): string {
  const raw =
    process.env.BASE_API__URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    DEFAULT_API_ORIGIN;
  return raw.trim().replace(/\/+$/, "").replace(/\/api\/v1$/, "");
}

export function getApiBaseUrl(): string {
  return `${getBackendOrigin()}/api/v1`;
}

export function isMockModeEnabled(): boolean {
  return process.env.NEXT_PUBLIC_MOCK_MODE === "true";
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly fields?: Record<string, string>;
  readonly requestId?: string;

  constructor(
    status: number,
    body: Partial<ApiErrorBody> & { message?: string; requestId?: string }
  ) {
    super(body.message || `API request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.code = body.error || `HTTP_${status}`;
    this.detail = body.detail || "";
    this.fields = body.fields;
    this.requestId = body.requestId;
  }

  get isValidation(): boolean {
    return this.status === 400 || this.status === 422;
  }
  get isForbidden(): boolean {
    return this.status === 403;
  }
  get isNotFound(): boolean {
    return this.status === 404;
  }
  get isConflict(): boolean {
    return this.status === 409;
  }
  get isUnavailable(): boolean {
    return this.status === 503 || this.status === 0;
  }
}

export function createIdempotencyKey(scope: string): string {
  if (typeof window === "undefined") {
    return globalThis.crypto.randomUUID();
  }
  try {
    const raw = window.sessionStorage.getItem(PENDING_IDEMPOTENCY_STORAGE_KEY);
    const map: Record<string, string> = raw ? (JSON.parse(raw) as Record<string, string>) : {};
    if (map[scope]) return map[scope];
    const key = globalThis.crypto.randomUUID();
    map[scope] = key;
    window.sessionStorage.setItem(PENDING_IDEMPOTENCY_STORAGE_KEY, JSON.stringify(map));
    return key;
  } catch {
    return globalThis.crypto.randomUUID();
  }
}

export function clearIdempotencyKey(scope: string): void {
  if (typeof window === "undefined") return;
  try {
    const raw = window.sessionStorage.getItem(PENDING_IDEMPOTENCY_STORAGE_KEY);
    if (!raw) return;
    const map = JSON.parse(raw) as Record<string, string>;
    delete map[scope];
    window.sessionStorage.setItem(PENDING_IDEMPOTENCY_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage quota or serialization errors.
  }
}

export interface ApiFetchOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  headers?: Record<string, string>;
}

type MockHandler = <T>(path: string, options: ApiFetchOptions) => Promise<T>;
let registeredMockHandler: MockHandler | null = null;

export function registerMockTransport(handler: MockHandler): void {
  registeredMockHandler = handler;
}

function normalizeBackendPath(path: string): string {
  const clean = path.startsWith("/") ? path : `/${path}`;
  if (
    clean.startsWith("/api/v1") ||
    clean.startsWith("/health/") ||
    clean === "/metrics" ||
    clean === "/openapi.json"
  ) {
    return clean;
  }
  return `/api/v1${clean}`;
}

function createRequestId(): string {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return `req_${globalThis.crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
  }
  return `req_${Date.now().toString(36)}`;
}

function buildFetchTarget(normalizedPath: string): string {
  // Browser requests go through Next.js same-origin proxy (/api/backend/*),
  // which reads server-side BASE_API__URL and avoids backend CORS issues.
  if (typeof window !== "undefined") {
    return `/api/backend${normalizedPath}`;
  }
  return `${getBackendOrigin()}${normalizedPath}`;
}

function parseApiErrorFromPayload(
  status: number,
  raw: unknown,
  fallbackMessage: string,
  headerRequestId?: string | null
): ApiError {
  if (raw && typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    const meta = obj.meta as Partial<BackendApiMeta> | undefined;
    const requestId = meta?.request_id || headerRequestId || undefined;

    if (obj.error && typeof obj.error === "object") {
      const errObj = obj.error as Partial<BackendErrorBody>;
      const fields: Record<string, string> = {};
      const detailParts: string[] = [];

      if (Array.isArray(errObj.details)) {
        for (const item of errObj.details) {
          if (item && typeof item === "object") {
            if (typeof item.field === "string" && typeof item.issue === "string") {
              fields[item.field] = item.issue;
              detailParts.push(`${item.field}: ${item.issue}`);
            } else {
              detailParts.push(JSON.stringify(item));
            }
          }
        }
      }

      return new ApiError(status, {
        error: errObj.code || `HTTP_${status}`,
        message: errObj.message || fallbackMessage,
        detail: detailParts.join("; "),
        fields: Object.keys(fields).length > 0 ? fields : undefined,
        requestId,
      });
    }

    return new ApiError(status, {
      error: typeof obj.error === "string" ? obj.error : `HTTP_${status}`,
      message: typeof obj.message === "string" ? obj.message : fallbackMessage,
      detail: typeof obj.detail === "string" ? obj.detail : "",
      requestId,
    });
  }

  return new ApiError(status, {
    error: `HTTP_${status}`,
    message: fallbackMessage,
    detail: "",
    requestId: headerRequestId || undefined,
  });
}

export async function apiFetchEnvelope<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<{ data: T; meta: BackendApiMeta | null }> {
  if (isMockModeEnabled()) {
    if (!registeredMockHandler) {
      const { handleMockRequest } = await import("@/lib/mock-adapter");
      registeredMockHandler = handleMockRequest;
    }
    const mockResult = await registeredMockHandler<T>(path, options);
    return { data: mockResult, meta: null };
  }

  const method = options.method ?? "GET";
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  options.signal?.addEventListener("abort", onExternalAbort, { once: true });

  const normalizedPath = normalizeBackendPath(path);
  const target = buildFetchTarget(normalizedPath);

  try {
    const response = await fetch(target, {
      method,
      headers: {
        Accept: "application/json",
        "X-Request-Id": createRequestId(),
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...options.headers,
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
      credentials: "include",
    });

    const headerRequestId = response.headers.get("X-Request-Id");

    if (response.status === 204) {
      return { data: undefined as T, meta: null };
    }

    let parsed: unknown = null;
    const text = await response.text();
    if (text) {
      try {
        parsed = JSON.parse(text) as unknown;
      } catch {
        parsed = { message: text };
      }
    }

    if (!response.ok) {
      throw parseApiErrorFromPayload(
        response.status,
        parsed,
        response.statusText || "Unexpected server error",
        headerRequestId
      );
    }

    if (parsed && typeof parsed === "object" && "success" in parsed) {
      const envelope = parsed as BackendEnvelope<T>;
      if (envelope.success === false) {
        throw parseApiErrorFromPayload(
          response.status,
          parsed,
          "Backend returned error envelope",
          headerRequestId
        );
      }
      return { data: envelope.data, meta: envelope.meta ?? null };
    }

    return { data: parsed as T, meta: null };
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(503, {
        error: "REQUEST_TIMEOUT",
        message: "Backend request timed out or was aborted.",
        detail: "Check backend availability and retry.",
      });
    }
    throw new ApiError(503, {
      error: "SERVICE_UNAVAILABLE",
      message: "Backend API is unreachable.",
      detail: `Failed to reach ${target}. Ensure FastAPI is running or enable NEXT_PUBLIC_MOCK_MODE=true.`,
    });
  } finally {
    globalThis.clearTimeout(timeoutId);
    options.signal?.removeEventListener("abort", onExternalAbort);
  }
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { data } = await apiFetchEnvelope<T>(path, options);
  return data;
}
