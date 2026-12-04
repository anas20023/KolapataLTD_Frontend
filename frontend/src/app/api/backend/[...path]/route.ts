import { NextRequest, NextResponse } from "next/server";

function resolveBackendOrigin(): string {
  const raw =
    process.env.BASE_API__URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    "http://127.0.0.1:8000";
  return raw.trim().replace(/\/+$/, "").replace(/\/api\/v1$/, "");
}

async function forwardToBackend(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const origin = resolveBackendOrigin();
  const targetUrl = new URL(`${origin}/${path.join("/")}`);
  request.nextUrl.searchParams.forEach((value, key) => {
    targetUrl.searchParams.append(key, value);
  });

  const headers = new Headers();
  const accept = request.headers.get("accept");
  const contentType = request.headers.get("content-type");
  const requestId = request.headers.get("x-request-id");
  const authorization = request.headers.get("authorization");

  if (accept) headers.set("accept", accept);
  if (contentType) headers.set("content-type", contentType);
  if (requestId) headers.set("x-request-id", requestId);
  if (authorization) headers.set("authorization", authorization);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const body = hasBody ? await request.text() : undefined;

  try {
    const upstream = await fetch(targetUrl, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
    });

    const responseHeaders = new Headers();
    const upstreamContentType =
      upstream.headers.get("content-type") || "application/json";
    responseHeaders.set("content-type", upstreamContentType);
    const upstreamRequestId = upstream.headers.get("x-request-id");
    if (upstreamRequestId) {
      responseHeaders.set("x-request-id", upstreamRequestId);
    }

    if (upstreamContentType.includes("text/event-stream") && upstream.body) {
      responseHeaders.set("cache-control", "no-cache, no-transform");
      return new NextResponse(upstream.body, {
        status: upstream.status,
        headers: responseHeaders,
      });
    }

    const responseText = await upstream.text();
    return new NextResponse(responseText, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch (err) {
    const detailMessage =
      err instanceof Error ? err.message : "Upstream connection failed";
    return NextResponse.json(
      {
        success: false,
        data: null,
        meta: {
          request_id: requestId || "proxy-unavailable",
          timestamp: new Date().toISOString(),
          api_version: "v1",
          pagination: null,
        },
        error: {
          code: "SERVICE_UNAVAILABLE",
          message: `Backend API is unreachable at ${origin}.`,
          details: [{ target: targetUrl.pathname, reason: detailMessage }],
        },
      },
      { status: 503 }
    );
  }
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return forwardToBackend(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return forwardToBackend(request, context);
}

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return forwardToBackend(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return forwardToBackend(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return forwardToBackend(request, context);
}
