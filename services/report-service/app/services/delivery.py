"""E-mail delivery of scheduled reports (BRD: scheduled report delivery).

When a report created by a schedule finishes, the PDF is e-mailed to the
schedule's recipients. The outcome is recorded on the report row
(``delivery_status``: sent, failed, not_configured or no_recipients) so the
UI can show it and an operator can resend.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.report import Report, ReportSchedule
from html import escape

from services.shared import email_brand, mailer

logger = logging.getLogger(__name__)


async def deliver_report(report: Report, pdf: bytes, data: Dict[str, Any], session: AsyncSession) -> str:
    schedule = (await session.execute(
        select(ReportSchedule).where(ReportSchedule.id == report.schedule_id))).scalar_one_or_none()
    recipients = [r for r in (schedule.recipients if schedule else []) or [] if r]
    if not recipients:
        status, error = "no_recipients", None
    elif not mailer.any_mail_configured():
        status, error = "not_configured", "Mail is not configured. Set Zoho Mail or SMTP_HOST and SMTP_FROM."
    else:
        name = schedule.name if schedule else "Scheduled report"
        client = data.get("client_name") or str(report.client_id)
        worst = data.get("health_score", 0)
        average = data.get("average_health_score", worst)
        subject = f"Baseline report: {name} ({client})"
        body = (f"Your scheduled Baseline report \"{name}\" for {client} is attached.\n\n"
                f"Assets: {data.get('total_assets', 0)}, worst health score: {worst}/100, "
                f"average of analysed assets: {average}/100, "
                f"open alerts: {data.get('open_alerts', 0)}." + email_brand.TEXT_FOOTER)
        html = email_brand.wrap_html(subject, (
            f'<h1 style="margin:0 0 8px;font-size:20px;line-height:1.3;font-weight:700;color:#0F172A;">{escape(name)}</h1>'
            f'<p style="margin:0 0 20px;color:#64748B;">Your scheduled report for {escape(str(client))} is attached as a PDF.</p>'
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="width:100%;font-size:14px;border-top:1px solid #E2E8F0;">'
            f'<tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#64748B;width:170px;">Assets</td><td style="padding:8px 0;">{escape(str(data.get("total_assets", 0)))}</td></tr>'
            f'<tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#64748B;">Worst health score</td><td style="padding:8px 0;"><strong style="color:#0D9488;">{escape(str(worst))}/100</strong></td></tr>'
            f'<tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#64748B;">Average of analysed assets</td><td style="padding:8px 0;">{escape(str(average))}/100</td></tr>'
            f'<tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#64748B;">Open alerts</td><td style="padding:8px 0;">{escape(str(data.get("open_alerts", 0)))}</td></tr>'
            '</table>'), preheader=f"Scheduled report for {client}")
        filename = f"Baseline-Pro_{'-'.join(str(client).split())}_{datetime.now(timezone.utc):%Y-%m-%d}.pdf"
        try:
            await mailer.send_with_attachment(recipients, subject, body, [(filename, pdf, "application/pdf")], html)
            status, error = "sent", None
        except mailer.MailError as exc:
            status, error = "failed", str(exc)
    report.delivery_status = status
    report.delivery_error = error
    report.delivered_at = datetime.now(timezone.utc) if status == "sent" else None
    logger.info("Report %s delivery: %s", report.id, status)
    return status
