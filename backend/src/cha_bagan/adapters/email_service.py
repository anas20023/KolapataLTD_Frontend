from __future__ import annotations

import html
import logging
import os
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

logger = logging.getLogger("cha_bagan.email")


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    from_email: str
    recipients: list[str]
    use_tls: bool
    use_ssl: bool

    @classmethod
    def from_env(cls) -> SmtpConfig:
        host = os.getenv("SMTP_HOST", "").strip()
        port_raw = os.getenv("SMTP_PORT", "587").strip()
        port = int(port_raw) if port_raw.isdigit() else 587
        username = os.getenv("SMTP_USERNAME", "").strip()
        password = os.getenv("SMTP_PASSWORD", "")
        from_email = (os.getenv("SMTP_FROM", "") or username).strip()
        raw_to = os.getenv("ALERT_EMAIL_TO", "").strip()
        recipients = [addr.strip() for addr in raw_to.split(",") if addr.strip()]
        use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes"}
        use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in {"1", "true", "yes"}
        return cls(
            host=host,
            port=port,
            username=username,
            password=password,
            from_email=from_email,
            recipients=recipients,
            use_tls=use_tls,
            use_ssl=use_ssl,
        )

    @property
    def configured(self) -> bool:
        return bool(self.host and self.from_email and self.recipients)


class SmtpEmailService:
    """SMTP email notification service reading credentials from backend environment."""

    def __init__(self, config: SmtpConfig | None = None) -> None:
        self._explicit_config = config

    @property
    def config(self) -> SmtpConfig:
        return self._explicit_config or SmtpConfig.from_env()

    def status(self) -> dict[str, Any]:
        cfg = self.config
        return {
            "configured": cfg.configured,
            "host": cfg.host or None,
            "port": cfg.port,
            "from_email": cfg.from_email or None,
            "recipients_count": len(cfg.recipients),
            "use_tls": cfg.use_tls,
            "use_ssl": cfg.use_ssl,
        }

    def send_email(
        self,
        *,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        to_addrs: list[str] | None = None,
    ) -> dict[str, Any]:
        cfg = self.config
        targets = to_addrs or cfg.recipients
        if not (cfg.host and cfg.from_email and targets):
            return {
                "sent": False,
                "status": "not_configured",
                "reason": "Set SMTP_HOST, SMTP_FROM (or SMTP_USERNAME), and ALERT_EMAIL_TO in backend/.env.",
            }

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = cfg.from_email
        msg["To"] = ", ".join(targets)
        msg.set_content(text_body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        try:
            if cfg.use_ssl:
                with smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=15) as server:
                    if cfg.username and cfg.password:
                        server.login(cfg.username, cfg.password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(cfg.host, cfg.port, timeout=15) as server:
                    server.ehlo()
                    if cfg.use_tls:
                        server.starttls()
                        server.ehlo()
                    if cfg.username and cfg.password:
                        server.login(cfg.username, cfg.password)
                    server.send_message(msg)
            return {"sent": True, "status": "sent", "recipients": targets}
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning("SMTP send failed: %s", exc)
            return {"sent": False, "status": "failed", "reason": f"{type(exc).__name__}: {exc}"}

    def _render_incident_html(
        self,
        *,
        event_type: str,
        inc_id: str,
        severity: str,
        summary: str,
        details: dict[str, Any],
    ) -> str:
        sev_u = severity.upper()
        if sev_u == "SEV-1":
            sev_bg, sev_fg, sev_border = "#FEF2F2", "#B91C1C", "#FECACA"
        elif sev_u == "SEV-2":
            sev_bg, sev_fg, sev_border = "#FFFBEB", "#B45309", "#FDE68A"
        elif event_type == "recovery.verified":
            sev_bg, sev_fg, sev_border = "#ECFDF5", "#047857", "#A7F3D0"
        else:
            sev_bg, sev_fg, sev_border = "#EFF6FF", "#1D4ED8", "#BFDBFE"

        event_labels = {
            "incident.detected": "Critical Incident Detected",
            "approval.requested": "Human Authorization Required",
            "incident.escalated": "Incident Escalated — Attention Required",
            "unusual.activity": "Unusual Activity Flagged by Guardrails",
            "smtp.test": "SMTP Alert Channel Ready",
        }
        headline = event_labels.get(event_type, event_type.replace(".", " ").title())
        sent_utc = datetime.now(UTC).strftime("%d %b %Y, %H:%M:%S UTC")

        rows_html = ""
        meta_items = [
            ("Incident ID", inc_id),
            ("Event", event_type),
            ("Severity", severity),
            ("Timestamp", sent_utc),
        ]
        for k, v in details.items():
            if k not in {"incident_id", "severity", "summary"} and v not in (None, ""):
                meta_items.append((k.replace("_", " ").title(), str(v)))

        for label, val in meta_items:
            rows_html += (
                "<tr>"
                f"<td style=\"padding:10px 14px;border-bottom:1px solid #E2E8F0;color:#64748B;font-size:12px;font-weight:600;width:36%;font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;\">{html.escape(label)}</td>"
                f"<td style=\"padding:10px 14px;border-bottom:1px solid #E2E8F0;color:#0F172A;font-size:12px;font-family:'IBM Plex Mono','SFMono-Regular',Menlo,Consolas,monospace;\">{html.escape(str(val))}</td>"
                "</tr>"
            )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
  </style>
</head>
<body style="margin:0;padding:0;background-color:#F1F5F9;font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0F172A;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F1F5F9;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;width:100%;background-color:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;box-shadow:0 4px 16px rgba(15,23,42,0.06);">
          <tr>
            <td style="background-color:#0F172A;padding:22px 28px;border-bottom:3px solid #10B981;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;font-size:15px;font-weight:700;letter-spacing:0.04em;color:#F8FAFC;">
                    CHA-BAGAN OPS AI
                  </td>
                  <td align="right">
                    <span style="display:inline-block;padding:4px 10px;border-radius:9999px;background-color:{sev_bg};color:{sev_fg};border:1px solid {sev_border};font-family:'IBM Plex Mono','SFMono-Regular',Menlo,Consolas,monospace;font-size:11px;font-weight:600;">
                      {html.escape(severity)}
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:28px;">
              <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#059669;margin-bottom:6px;font-family:'IBM Plex Mono','SFMono-Regular',Menlo,Consolas,monospace;">
                {html.escape(event_type)}
              </div>
              <h1 style="margin:0 0 14px 0;font-size:20px;line-height:1.3;font-weight:700;color:#0F172A;font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
                {html.escape(headline)}
              </h1>
              <div style="background-color:#F8FAFC;border-left:4px solid #0F172A;border-radius:6px;padding:14px 16px;margin-bottom:22px;font-size:14px;line-height:1.55;color:#1E293B;font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
                {html.escape(summary or "Autonomous incident update recorded.")}
              </div>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #E2E8F0;border-radius:8px;border-collapse:separate;overflow:hidden;">
                {rows_html}
              </table>
            </td>
          </tr>
          <tr>
            <td style="background-color:#F8FAFC;padding:16px 28px;border-top:1px solid #E2E8F0;font-size:11px;color:#64748B;font-family:'Plus Jakarta Sans','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
              Sent automatically by <strong>CHA-BAGAN OPS AI</strong> Autonomous Incident Commander · Kolapata Pay SRE
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    def send_incident_notification(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        inc_id = str(payload.get("incident_id", "unknown"))
        severity = str(payload.get("severity", "INFO"))
        summary = str(payload.get("summary", ""))
        extra = "\n".join(f"- {k}: {v}" for k, v in payload.items() if k != "summary")
        subject = f"[CHA-BAGAN OPS AI] {severity} {event_type} ({inc_id})"
        text_body = f"Event: {event_type}\nIncident: {inc_id}\nSeverity: {severity}\n\nSummary:\n{summary}\n\nDetails:\n{extra}\n"
        html_body = self._render_incident_html(
            event_type=event_type,
            inc_id=inc_id,
            severity=severity,
            summary=summary,
            details=payload,
        )
        return self.send_email(subject=subject, text_body=text_body, html_body=html_body)
