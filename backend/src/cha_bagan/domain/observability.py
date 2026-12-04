from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PlatformAlert:
    id: str
    name: str
    severity: str
    state: str
    condition: str
    recovery_condition: str
    window: str
    evidence_id: str
    fired_at: str


def evaluate_dead_man_switch(
    last_tick_utc: datetime | None,
    now_utc: datetime,
    max_silence_seconds: int = 120,
) -> tuple[bool, float | None]:
    """Return (healthy, silence_seconds). Tripped when no tick within max_silence_seconds."""
    if last_tick_utc is None:
        return False, None
    age = max(0.0, (now_utc - last_tick_utc).total_seconds())
    return age <= max_silence_seconds, age


def evaluate_three_alerts(
    *,
    burn_1h: float,
    burn_5m: float,
    burn_threshold: float,
    worker_heartbeat_age_s: float | None,
    worker_stall_threshold_s: float,
    controller_reverted: bool,
    now_iso: str,
) -> list[PlatformAlert]:
    """Evaluate the 3 mandatory 14B alerts with explicit conditions, windows, and recovery criteria."""
    burn_firing = burn_1h >= burn_threshold and burn_5m >= burn_threshold
    worker_stalled = worker_heartbeat_age_s is None or worker_heartbeat_age_s > worker_stall_threshold_s

    return [
        PlatformAlert(
            id="ALT-01",
            name="Paired-Window SLO Page Burn",
            severity="SEV-1",
            state="firing" if burn_firing else "cleared",
            condition=f"1h ({burn_1h:.1f}x) and 5m ({burn_5m:.1f}x) >= {burn_threshold:.1f}x",
            recovery_condition=f"1h or 5m burn < {burn_threshold:.1f}x",
            window="1h / 5m",
            evidence_id="SLO-GATEWAY-EDGE",
            fired_at=now_iso,
        ),
        PlatformAlert(
            id="ALT-02",
            name="Worker Heartbeat & Queue Age",
            severity="SEV-2",
            state="firing" if worker_stalled else "cleared",
            condition=f"worker heartbeat age ({worker_heartbeat_age_s if worker_heartbeat_age_s is not None else 'missing'}) > {worker_stall_threshold_s:.0f}s",
            recovery_condition=f"worker heartbeat age <= {worker_stall_threshold_s:.0f}s",
            window="60s",
            evidence_id="PLATFORM-WORKER",
            fired_at=now_iso,
        ),
        PlatformAlert(
            id="ALT-03",
            name="Self-Healing Controller Reversion",
            severity="SEV-2",
            state="firing" if controller_reverted else "cleared",
            condition="Desired/live state regressed after remediation action",
            recovery_condition="GitOps desired state synced and verified",
            window="5m",
            evidence_id="GITOPS-CONTROLLER",
            fired_at=now_iso,
        ),
    ]
