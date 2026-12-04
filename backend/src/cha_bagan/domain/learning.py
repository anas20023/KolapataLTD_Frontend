from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cha_bagan.domain.models import HistoryEvent, Incident


@dataclass(frozen=True)
class OperatorCorrection:
    id: str
    incident_id: str
    mechanism: str
    entity: str
    original_cause: str
    corrected_cause: str
    actor: str
    recorded_at: datetime


@dataclass(frozen=True)
class CalibrationMetrics:
    attribution_precision: float | None
    assessed_confirmed: int
    correct_abstention_rate: float | None
    insufficient_cases: int
    evidence_path_validity: float | None
    checked_paths: int


def find_applicable_corrections(
    corrections: list[OperatorCorrection],
    *,
    mechanism: str,
    entity: str,
) -> list[OperatorCorrection]:
    """Retrieve prior operator corrections matching exact mechanism and entity."""
    return [c for c in corrections if c.mechanism == mechanism and c.entity == entity]


def compute_calibration_metrics(
    *,
    confirmed_correct: int,
    confirmed_total: int,
    abstained_correct: int,
    insufficient_total: int,
    valid_evidence_paths: int,
    checked_evidence_paths: int,
) -> CalibrationMetrics:
    """Compute calibration ratios with explicit denominators; return None if denominator is zero."""
    return CalibrationMetrics(
        attribution_precision=(confirmed_correct / confirmed_total) if confirmed_total > 0 else None,
        assessed_confirmed=confirmed_total,
        correct_abstention_rate=(abstained_correct / insufficient_total) if insufficient_total > 0 else None,
        insufficient_cases=insufficient_total,
        evidence_path_validity=(valid_evidence_paths / checked_evidence_paths) if checked_evidence_paths > 0 else None,
        checked_paths=checked_evidence_paths,
    )


def generate_post_incident_review(
    *,
    incident: Incident,
    history: list[HistoryEvent],
    gaps: list[str],
    lessons: list[str],
) -> dict[str, Any]:
    """Generate a structured Post-Incident Review (PIR) from durable incident & history records."""
    return {
        "incident_id": incident.id,
        "summary": incident.summary,
        "severity": incident.severity.value,
        "status": incident.status.value,
        "attributed_cause": incident.attributed_cause,
        "blast_radius": incident.blast_radius,
        "error_budget_consumed": incident.error_budget_consumed,
        "timeline": [
            {
                "event_type": e.event_type,
                "actor": e.actor,
                "timestamp": e.timestamp.isoformat(),
                "note": e.note,
            }
            for e in history
        ],
        "gaps": gaps,
        "corrective_lessons": lessons,
    }
