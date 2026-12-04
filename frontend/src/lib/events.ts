import { isMockModeEnabled } from "@/lib/api";
import type { StreamEventDto } from "@/types/api";

export type StreamConnectionState =
  | "mock"
  | "connected"
  | "polling"
  | "reconnecting"
  | "offline";

export interface EventStreamCallbacks {
  onEvent: (event: StreamEventDto) => void;
  onStateChange: (state: StreamConnectionState) => void;
  onGap?: () => void;
}

export function subscribeConsoleEvents(callbacks: EventStreamCallbacks): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }

  if (isMockModeEnabled()) {
    callbacks.onStateChange("mock");
    return () => {};
  }

  const sseEnabled = process.env.NEXT_PUBLIC_ENABLE_SSE === "true";

  let closed = false;
  let lastEventId: string | null = null;
  let eventSource: EventSource | null = null;
  let pollTimer: number | null = null;
  let reconnectTimer: number | null = null;

  const stopPolling = () => {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  };

  const startPolling = (intervalMs: number) => {
    if (pollTimer !== null || document.visibilityState === "hidden") return;
    callbacks.onStateChange("polling");
    pollTimer = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      callbacks.onGap?.();
    }, intervalMs);
  };

  const connectSse = () => {
    if (closed || document.visibilityState === "hidden") return;
    const url = new URL("/api/backend/api/v1/events", window.location.origin);
    if (lastEventId) {
      url.searchParams.set("lastEventId", lastEventId);
    }

    eventSource = new EventSource(url.toString(), { withCredentials: true });

    eventSource.onopen = () => {
      callbacks.onStateChange("connected");
      stopPolling();
    };

    eventSource.onmessage = (msg) => {
      if (msg.lastEventId) {
        lastEventId = msg.lastEventId;
      }
      try {
        const parsed = JSON.parse(msg.data) as StreamEventDto;
        callbacks.onEvent(parsed);
      } catch {
        // Ignore malformed keepalive frames.
      }
    };

    eventSource.onerror = () => {
      eventSource?.close();
      eventSource = null;
      if (closed) return;
      callbacks.onStateChange("reconnecting");
      startPolling(30_000);
      reconnectTimer = window.setTimeout(connectSse, 15_000);
    };
  };

  const handleVisibility = () => {
    if (document.visibilityState === "hidden") {
      eventSource?.close();
      eventSource = null;
      stopPolling();
    } else if (!closed) {
      callbacks.onGap?.();
      if (sseEnabled && !eventSource) {
        connectSse();
      } else if (!sseEnabled) {
        startPolling(30_000);
      }
    }
  };

  document.addEventListener("visibilitychange", handleVisibility);

  if (sseEnabled) {
    connectSse();
  } else {
    startPolling(30_000);
  }

  return () => {
    closed = true;
    document.removeEventListener("visibilitychange", handleVisibility);
    eventSource?.close();
    stopPolling();
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer);
    }
  };
}
