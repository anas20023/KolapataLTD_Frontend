import { getApiBaseUrl, isMockModeEnabled } from "@/lib/api";
import type { StreamEventDto } from "@/types/api";

export type StreamConnectionState = "mock" | "connected" | "reconnecting" | "offline";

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

  const startPollingFallback = () => {
    if (pollTimer !== null || document.visibilityState === "hidden") return;
    pollTimer = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      callbacks.onGap?.();
    }, 4000);
  };

  const connect = () => {
    if (closed || document.visibilityState === "hidden") return;
    const url = new URL(`${getApiBaseUrl()}/events`);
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
      startPollingFallback();
      reconnectTimer = window.setTimeout(connect, 5000);
    };
  };

  const handleVisibility = () => {
    if (document.visibilityState === "hidden") {
      eventSource?.close();
      eventSource = null;
      stopPolling();
    } else if (!eventSource && !closed) {
      callbacks.onGap?.();
      connect();
    }
  };

  document.addEventListener("visibilitychange", handleVisibility);
  connect();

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
