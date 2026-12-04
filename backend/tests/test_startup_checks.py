from __future__ import annotations

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.startup_checks import check_external_services


def test_startup_checks_report_connected_and_failed_without_secrets() -> None:
    store = SqlAlchemyAuditStore("sqlite:///:memory:")
    lines: list[str] = []

    def fake_probe(url: str) -> tuple[bool, str]:
        if "prometheus" in url:
            return True, "HTTP 200"
        return False, "ConnectError: connection refused"

    results = check_external_services(
        store,
        env_map={
            "PROMETHEUS_URL": "http://user:secretpass@prometheus.local:9090",
            "LLM_BASE_URL": "http://llm.local:11434/v1",
        },
        http_probe=fake_probe,
        emit=lines.append,
    )

    by_name = {r.service: r for r in results}
    assert by_name["PostgreSQL"].connected is True
    assert by_name["Prometheus"].connected is True
    assert by_name["LLM Provider"].connected is False
    assert "ConnectError" in by_name["LLM Provider"].reason

    output = "\n".join(lines)
    assert "PostgreSQL" in output and "CONNECTED" in output
    assert "LLM Provider" in output and "NOT CONNECTED" in output
    assert "secretpass" not in output


def test_startup_checks_reports_db_failure_reason() -> None:
    class BrokenStore:
        class _Url:
            def render_as_string(self, hide_password: bool = True) -> str:
                return "postgresql+psycopg://user:***@db.prisma.io:5432/postgres"

        class _Engine:
            url = None

        engine = _Engine()
        engine.url = _Url()  # type: ignore[assignment]

        def ping(self) -> bool:
            raise TimeoutError("timed out")

    lines: list[str] = []
    results = check_external_services(
        BrokenStore(),  # type: ignore[arg-type]
        env_map={},
        emit=lines.append,
    )
    assert results[0].service == "PostgreSQL"
    assert results[0].connected is False
    assert "TimeoutError" in results[0].reason
    assert any("PostgreSQL" in line and "NOT CONNECTED" in line for line in lines)
