# Service Topology and Control-Plane Configuration Objects

## Kolapata Pay Service Topology
- **Edge Request Path**: `gateway-edge` -> `payments-api` -> (`ledger-service`, `kyc-service`, `fx-rates-service`)
- **Off-Path Services**: `settlement-service`, `notification-service`, `fx-rates-cache`
- **Identity Discipline**: Never confuse similarly named resources such as `fx-rates-service` (edge currency service) and `fx-rates-cache` (off-path cache). Always verify exact object kind, workload identity, and observed span/log caller-callee pairs.

## Mesh & Platform Configuration Objects
- **DestinationRule**: Governs per-destination client connection pools (`trafficPolicy.connectionPool.tcp.maxConnections`, `http.http1MaxPendingRequests`) and outlier detection (`outlierDetection`). Setting tiny limits (e.g., `maxConnections: 20`, `http1MaxPendingRequests: 10`) triggers immediate caller-side `UO` overflow under load, sometimes activating only during peak traffic after a quiet deploy.
- **VirtualService**: Governs canary route weights (`http[i].route[canary].weight`), retry attempts (`retries.attempts`), and request timeouts.
- **EnvoyFilter**: Configures local HTTP token buckets (`token_bucket.tokens_per_fill`) that emit `RL` `429` shedding.
- **Four Change Sources**: Search across `git` commits, `gitops` sync events, `k8s_audit` events, and `feature_flag` flips, distinguishing human authors, merger actors, automation bots, and service accounts.
