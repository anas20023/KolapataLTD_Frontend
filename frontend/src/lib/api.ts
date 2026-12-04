import type { ApiErrorBody } from "@/types/api";

const DEFAULT_API_BASE = "http://localhost:8080/api/v1";
const DEFAULT_TIMEOUT_MS = 10_000;
const PENDING_IDEMPOTENCY_STORAGE_KEY = "cha-bagan-pending-idempotency-keys";

export function getApiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE).replace(/\/$/, "");
}

export function isMockModeEnabled(): boolean {
  return process.env.NEXT_PUBLIC_MOCK_MODE === "true";
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly fields?: Record<string, string>;

  constructor(status: number, body: Partial<ApiErrorBody> & { message?: string }) {
    super(body.message || `API request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.code = body.error || `HTTP_${status}`;
    this.detail = body.detail || "";
    this.fields = body.fields;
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

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  if (isMockModeEnabled()) {
    if (!registeredMockHandler) {
      const { handleMockRequest } = await import("@/lib/mock-adapter");
      registeredMockHandler = handleMockRequest;
    }
    return registeredMockHandler<T>(path, options);
  }

  const method = options.method ?? "GET";
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  options.signal?.addEventListener("abort", onExternalAbort, { once: true });

  try {
    const response = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers: {
        Accept: "application/json",
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...options.headers,
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
      credentials: "include",
    });

    if (!response.ok) {
      let errorBody: Partial<ApiErrorBody> = {};
      try {
        errorBody = (await response.json()) as Partial<ApiErrorBody>;
      } catch {
        errorBody = { message: response.statusText || "Unexpected server error" };
      }
      throw new ApiError(response.status, errorBody);
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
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
      error: "BACKEND_UNAVAILABLE",
      message: "Backend API is unreachable.",
      detail: `Failed to reach ${getApiBaseUrl()}${path}. Ensure the backend is running or enable NEXT_PUBLIC_MOCK_MODE=true.`,
    });
  } finally {
    globalThis.clearTimeout(timeoutId);
    options.signal?.removeEventListener("abort", onExternalAbort);
  }
}
