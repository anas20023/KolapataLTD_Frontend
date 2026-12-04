# Envoy Service-Mesh Response Flags and Failure Modes

## Response Flag Discrimination
- **UO (Upstream Overflow)**: Envoy circuit-breaker overflow on tcp/http connection pool or `http1MaxPendingRequests`. Produces fast local `503` failures reported at `reporter=source` (caller sidecar/gateway), often while upstream pods show `8/8 Ready` and low CPU/latency. Key metric signatures include `upstream_cx_overflow` and `upstream_rq_pending_overflow`.
- **RL (Rate Limited)**: Local rate-limiter (`EnvoyFilter` token bucket) shedding excess requests with HTTP `429` before traffic reaches upstream applications. Track shed volume separately from application contract error rate.
- **UH (No Healthy Upstream)**: Endpoint ejection via outlier detection when consecutive 5xx thresholds trip; inspect `outlier_detection` gauges alongside destination server health.
- **UT (Upstream Request Timeout)**: Upstream deadline exceeded (`504`), where span latencies match configured route/cluster timeout rather than fast 1-5ms queue rejections.
- **UC (Upstream Reset / Connection Termination)**: TCP/HTTP connection closed prematurely (`503`), commonly pod termination, keepalive idle mismatch, or HTTP/2 stream reset.
- **Genuine Upstream 5xx**: Supported by **both** caller (`reporter=source`) and destination server telemetry (`reporter=destination` and server spans returning 5xx or upstream database pool saturation). Always compare client spans vs server spans before blaming mesh configuration.
