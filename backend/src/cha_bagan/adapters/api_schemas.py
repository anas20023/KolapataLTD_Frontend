from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ErrorCode(StrEnum):
    # Client
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    INCIDENT_NOT_FOUND = "INCIDENT_NOT_FOUND"
    APPROVAL_NOT_FOUND = "APPROVAL_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    # Business / workflow
    INVALID_STATE_TRANSITION = "INVALID_STATE_TRANSITION"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_EXPIRED = "APPROVAL_EXPIRED"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    POLICY_BLOCKED_CONFLICT = "POLICY_BLOCKED_CONFLICT"
    SAFETY_CHECK_FAILED = "SAFETY_CHECK_FAILED"
    REMEDIATION_REJECTED = "REMEDIATION_REJECTED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    INCIDENT_ALREADY_CLOSED = "INCIDENT_ALREADY_CLOSED"
    STALE_RESOURCE_VERSION = "STALE_RESOURCE_VERSION"
    # Infrastructure / server
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    DATABASE_ERROR = "DATABASE_ERROR"
    EXTERNAL_SERVICE_ERROR = "EXTERNAL_SERVICE_ERROR"
    AI_PROVIDER_ERROR = "AI_PROVIDER_ERROR"
    TELEMETRY_UNAVAILABLE = "TELEMETRY_UNAVAILABLE"
    DEPENDENCY_TIMEOUT = "DEPENDENCY_TIMEOUT"


ERROR_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.INVALID_REQUEST: 400,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.RESOURCE_NOT_FOUND: 404,
    ErrorCode.INCIDENT_NOT_FOUND: 404,
    ErrorCode.APPROVAL_NOT_FOUND: 404,
    ErrorCode.RESOURCE_CONFLICT: 409,
    ErrorCode.DUPLICATE_REQUEST: 409,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.RATE_LIMIT_EXCEEDED: 429,
    ErrorCode.UNSUPPORTED_OPERATION: 405,
    ErrorCode.INVALID_STATE_TRANSITION: 409,
    ErrorCode.APPROVAL_REQUIRED: 409,
    ErrorCode.APPROVAL_EXPIRED: 409,
    ErrorCode.POLICY_VIOLATION: 409,
    ErrorCode.KILL_SWITCH_ACTIVE: 409,
    ErrorCode.POLICY_BLOCKED_CONFLICT: 409,
    ErrorCode.SAFETY_CHECK_FAILED: 409,
    ErrorCode.REMEDIATION_REJECTED: 409,
    ErrorCode.VERIFICATION_FAILED: 409,
    ErrorCode.INCIDENT_ALREADY_CLOSED: 409,
    ErrorCode.STALE_RESOURCE_VERSION: 409,
    ErrorCode.INTERNAL_SERVER_ERROR: 500,
    ErrorCode.SERVICE_UNAVAILABLE: 503,
    ErrorCode.DATABASE_ERROR: 503,
    ErrorCode.EXTERNAL_SERVICE_ERROR: 502,
    ErrorCode.AI_PROVIDER_ERROR: 503,
    ErrorCode.TELEMETRY_UNAVAILABLE: 503,
    ErrorCode.DEPENDENCY_TIMEOUT: 504,
}


class PaginationMeta(BaseModel):
    page: int | None = None
    page_size: int
    total_items: int | None = None
    total_pages: int | None = None
    has_next: bool
    has_previous: bool
    next_cursor: str | None = None


class ApiMeta(BaseModel):
    request_id: str
    timestamp: str
    api_version: str = "v1"
    pagination: PaginationMeta | None = None


class ApiErrorBody(BaseModel):
    code: ErrorCode
    message: str
    details: list[dict[str, Any]] = Field(default_factory=list)


class ApiResponse[T](BaseModel):
    success: bool = True
    data: T
    meta: ApiMeta
    error: None = None


class ApiErrorResponse(BaseModel):
    success: bool = False
    data: None = None
    meta: ApiMeta
    error: ApiErrorBody


class AppApiError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        details: list[dict[str, Any]] | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []
        self.status_code = status_code or ERROR_HTTP_STATUS.get(code, 500)
