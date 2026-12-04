import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { ApiError, apiFetch, apiFetchEnvelope } from "../api";
import { fetchIncidents } from "../backend-adapter";

describe("Frontend API envelope & error handling", () => {
  const originalEnv = process.env.NEXT_PUBLIC_MOCK_MODE;

  beforeEach(() => {
    process.env.NEXT_PUBLIC_MOCK_MODE = "false";
  });

  afterEach(() => {
    process.env.NEXT_PUBLIC_MOCK_MODE = originalEnv;
    vi.restoreAllMocks();
  });

  it("unwraps standardized {success, data, meta, error} envelopes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            success: true,
            data: [{ id: "INC-001", severity: "SEV-1", status: "DETECTED" }],
            meta: {
              request_id: "req_test123",
              timestamp: "2026-12-05T00:00:00Z",
              api_version: "v1",
              pagination: {
                page: 1,
                page_size: 20,
                total_items: 901,
                total_pages: 46,
                has_next: true,
                has_previous: false,
                next_cursor: null,
              },
            },
            error: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    const res = await fetchIncidents({ page: 1, page_size: 20 });
    expect(res.items).toHaveLength(1);
    expect(res.total).toBe(901);
    expect(res.pagination?.total_pages).toBe(46);
    expect(res.source).toBe("live");
  });

  it("maps HTTP 409 error envelope into ApiError.isConflict", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            success: false,
            data: null,
            meta: {
              request_id: "req_conflict",
              timestamp: "2026-12-05T00:00:00Z",
              api_version: "v1",
              pagination: null,
            },
            error: {
              code: "IDEMPOTENCY_CONFLICT",
              message: "Idempotency key reused with mismatched payload.",
              details: [{ field: "idempotency_key", issue: "digest mismatch" }],
            },
          }),
          { status: 409, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    await expect(apiFetch("/incidents/INC-001/actions", { method: "POST", body: {} })).rejects.toSatisfy(
      (err: unknown) =>
        err instanceof ApiError &&
        err.isConflict &&
        err.code === "IDEMPOTENCY_CONFLICT" &&
        err.requestId === "req_conflict" &&
        err.fields?.idempotency_key === "digest mismatch"
    );
  });

  it("maps network disconnect into 503 SERVICE_UNAVAILABLE ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    await expect(apiFetchEnvelope("/platform/status")).rejects.toSatisfy(
      (err: unknown) => err instanceof ApiError && err.isUnavailable && err.code === "SERVICE_UNAVAILABLE"
    );
  });
});
