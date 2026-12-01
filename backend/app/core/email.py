"""
Email notification module — Python smtplib (equivalent to Node's nodemailer).

All sending is fire-and-forget: errors are logged but never raise so that
a failed email never breaks the main request flow.

Events handled:
  1. request_sent          — student sends a mentorship request → mentor notified
  2. request_accepted      — mentor accepts → student notified
  3. request_declined      — mentor declines → student notified
  4. application_approved  — admin approves alumni/student-mentor application
  5. application_rejected  — admin rejects application
  6. cycle_ended           — mentor ends cycle → both notified + cert download link

Usage:
    from app.core.email import send_email, emails

    # Send a pre-built notification:
    emails.request_sent(
        mentor_email="mentor@example.com",
        mentor_name="Rashi Agarwal",
        student_name="Sanchi Sharma",
        goal="I want to become a UI/UX designer...",
    )
"""
from __future__ import annotations

import logging
import smtplib
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

# ─── Brand colours (match the dark theme) ────────────────────────────────────
_NAVY   = "#0f172a"
_GOLD   = "#f59e0b"
_ACCENT = "#3b82f6"
_LIGHT  = "#f8fafc"
_GRAY   = "#64748b"

# ─── Base HTML layout ─────────────────────────────────────────────────────────

def _base_template(title: str, body_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>{title}</title>
</head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:32px 0;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0"
             style="max-width:600px;width:100%;border-radius:12px;overflow:hidden;
                    box-shadow:0 4px 24px rgba(0,0,0,0.12);">

        <!-- Header -->
        <tr>
          <td style="background:{_NAVY};padding:28px 36px 20px;">
            <p style="margin:0;font-size:22px;font-weight:700;color:#ffffff;
                      letter-spacing:-0.3px;">⚡ AlumniLink</p>
            <p style="margin:4px 0 0;font-size:11px;font-weight:600;
                      color:{_GOLD};letter-spacing:2px;text-transform:uppercase;">
              Mentorship Network</p>
          </td>
        </tr>

        <!-- Gold accent line -->
        <tr><td style="background:{_GOLD};height:3px;"></td></tr>

        <!-- Body -->
        <tr>
          <td style="background:#ffffff;padding:36px 36px 28px;">
            {body_html}
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="background:{_LIGHT};padding:18px 36px;text-align:center;
                     font-size:11px;color:{_GRAY};border-top:1px solid #e2e8f0;">
            AlumniLink Mentorship Network &nbsp;·&nbsp;
            <a href="https://alumnilink-mentorship-jmsmyjwub-rasagixs-projects.vercel.app"
               style="color:{_ACCENT};text-decoration:none;">Visit Platform</a>
            <br/>You are receiving this because you have an account on AlumniLink.
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""


def _btn(label: str, url: str) -> str:
    return (
        f'<a href="{url}" style="display:inline-block;margin-top:20px;'
        f'padding:12px 28px;background:{_ACCENT};color:#ffffff;'
        f'font-size:14px;font-weight:600;border-radius:8px;'
        f'text-decoration:none;letter-spacing:0.2px;">{label}</a>'
    )


def _h1(text: str) -> str:
    return (
        f'<h1 style="margin:0 0 8px;font-size:22px;font-weight:700;'
        f'color:{_NAVY};line-height:1.3;">{text}</h1>'
    )


def _p(text: str, muted: bool = False) -> str:
    color = _GRAY if muted else "#334155"
    return (
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.6;'
        f'color:{color};">{text}</p>'
    )


def _divider() -> str:
    return '<hr style="border:none;border-top:1px solid #e2e8f0;margin:24px 0;"/>'


def _quote(text: str) -> str:
    short = text[:200] + ("…" if len(text) > 200 else "")
    return (
        f'<blockquote style="margin:16px 0;padding:12px 16px;'
        f'border-left:3px solid {_GOLD};background:#fffbeb;'
        f'border-radius:0 6px 6px 0;font-size:14px;color:{_GRAY};'
        f'font-style:italic;">{short}</blockquote>'
    )


# ─── Low-level send ───────────────────────────────────────────────────────────

def send_email(
    to: str,
    subject: str,
    html: str,
    cc: Optional[str] = None,
) -> None:
    """
    Send one HTML email. Silently logs and returns on any failure —
    never raises, so the calling endpoint is never affected.
    """
    if not settings.email_enabled:
        logger.debug("Email disabled (SMTP_USER not set). Skipping: %s", subject)
        return

    def _send() -> None:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"]    = settings.FROM_EMAIL or f"AlumniLink <{settings.SMTP_USER}>"
            msg["To"]      = to
            if cc:
                msg["Cc"]  = cc

            msg.attach(MIMEText(html, "html", "utf-8"))

            recipients = [to] + ([cc] if cc else [])

            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
                server.ehlo()
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.SMTP_USER, recipients, msg.as_string())

            logger.info("Email sent → %s | %s", to, subject)

        except Exception as exc:
            logger.warning("Email failed → %s | %s | %s", to, subject, exc)

    # Run in background thread so it doesn't slow down the HTTP response
    threading.Thread(target=_send, daemon=True).start()


# ─── Notification templates ───────────────────────────────────────────────────

PLATFORM_URL = "https://alumnilink-mentorship-jmsmyjwub-rasagixs-projects.vercel.app"


class _Emails:
    """Namespace for all notification helpers."""

    # ── 0. Student account created successfully ───────────────────────────────
    def student_welcome(
        self,
        *,
        student_email: str,
        student_name: str,
    ) -> None:
        body = (
            _h1(f"Welcome to AlumniLink, {student_name}! 🎉") +
            _p("Your student account has been created successfully. You are now part of the AlumniLink Mentorship Network.") +
            _divider() +
            _p("Here's what you can do next:") +
            "<ul style='margin:0 0 16px;padding-left:20px;color:#334155;font-size:15px;line-height:2;'>"
            "<li>Browse our <strong>Mentor Directory</strong> to find the right mentor for your goals</li>"
            "<li>Use <strong>AI Matching</strong> to get personalised mentor recommendations</li>"
            "<li>Send a <strong>mentorship request</strong> and start your 12-week programme</li>"
            "</ul>" +
            _divider() +
            _p("Your college email is your verified identity on AlumniLink. Keep it safe.", muted=True) +
            _btn("Go to My Dashboard", f"{PLATFORM_URL}/student/dashboard")
        )
        send_email(
            to=student_email,
            subject="🎓 Welcome to AlumniLink — Your account is ready!",
            html=_base_template("Welcome to AlumniLink", body),
        )

    # ── 1. Student sends a mentorship request → notify mentor ────────────────
    def request_sent(
        self,
        *,
        mentor_email: str,
        mentor_name: str,
        student_name: str,
        goal: str,
        weekly_hours: str,
    ) -> None:
        body = (
            _h1(f"New mentorship request from {student_name}") +
            _p(f"Hi {mentor_name}, a student has sent you a mentorship request on AlumniLink.") +
            _divider() +
            _p("<strong>Their goal:</strong>") +
            _quote(goal) +
            _p(f"<strong>Availability:</strong> {weekly_hours} hours per week", muted=True) +
            _divider() +
            _p("Log in to review and accept or decline the request.") +
            _btn("Review Request", f"{PLATFORM_URL}/alumni/requests")
        )
        send_email(
            to=mentor_email,
            subject=f"🎓 New mentorship request from {student_name}",
            html=_base_template("New Mentorship Request", body),
        )

    # ── 2. Mentor accepts → notify student ───────────────────────────────────
    def request_accepted(
        self,
        *,
        student_email: str,
        student_name: str,
        mentor_name: str,
        mentor_title: Optional[str] = None,
        mentor_company: Optional[str] = None,
    ) -> None:
        mentor_info = mentor_name
        if mentor_title or mentor_company:
            extras = ", ".join(filter(None, [mentor_title, mentor_company]))
            mentor_info = f"{mentor_name} ({extras})"

        body = (
            _h1("Your mentorship request was accepted! 🎉") +
            _p(f"Hi {student_name}, great news — <strong>{mentor_info}</strong> has accepted your mentorship request.") +
            _divider() +
            _p("Your 12-week programme is now active. Head to your LMS to view your roadmap and upcoming modules.") +
            _btn("Open My LMS", f"{PLATFORM_URL}/student/lms")
        )
        send_email(
            to=student_email,
            subject=f"✅ {mentor_name} accepted your mentorship request!",
            html=_base_template("Request Accepted", body),
        )

    # ── 3. Mentor declines → notify student ──────────────────────────────────
    def request_declined(
        self,
        *,
        student_email: str,
        student_name: str,
        mentor_name: str,
    ) -> None:
        body = (
            _h1("Your mentorship request was declined") +
            _p(f"Hi {student_name}, <strong>{mentor_name}</strong> was unable to accept your request at this time.") +
            _divider() +
            _p("Don't worry — there are many other mentors on the platform. Browse the directory to find your next match.") +
            _btn("Browse Mentors", f"{PLATFORM_URL}/student/directory")
        )
        send_email(
            to=student_email,
            subject=f"Your request to {mentor_name} was declined",
            html=_base_template("Request Declined", body),
        )

    # ── 4. Admin approves alumni/student-mentor application ──────────────────
    def application_approved(
        self,
        *,
        applicant_email: str,
        applicant_name: str,
        mentor_type: str = "alumni",
    ) -> None:
        role_label = "Student Mentor" if mentor_type == "student_mentor" else "Alumni Mentor"
        body = (
            _h1(f"Your {role_label} application was approved! 🎉") +
            _p(f"Hi {applicant_name}, we're excited to welcome you as a <strong>{role_label}</strong> on AlumniLink.") +
            _divider() +
            _p("Your account is now active. Sign in to set up your mentor profile, set your availability, and start accepting student requests.") +
            _btn("Sign In Now", f"{PLATFORM_URL}/login")
        )
        send_email(
            to=applicant_email,
            subject="✅ Your AlumniLink mentor application has been approved!",
            html=_base_template("Application Approved", body),
        )

    # ── 5. Admin rejects application ─────────────────────────────────────────
    def application_rejected(
        self,
        *,
        applicant_email: str,
        applicant_name: str,
        reason: Optional[str] = None,
    ) -> None:
        reason_block = (_p(f"<strong>Reason:</strong> {reason}") + _divider()) if reason else _divider()
        body = (
            _h1("Application update") +
            _p(f"Hi {applicant_name}, after review your AlumniLink mentor application was not approved at this time.") +
            reason_block +
            _p("If you believe this is a mistake, please contact your institution's admin for further clarification.", muted=True)
        )
        send_email(
            to=applicant_email,
            subject="Update on your AlumniLink mentor application",
            html=_base_template("Application Update", body),
        )

    # ── 6. Mentor ends cycle → notify both + certificate link ────────────────
    def cycle_ended(
        self,
        *,
        student_email: str,
        student_name: str,
        mentor_email: str,
        mentor_name: str,
        domain: str,
        total_weeks: int,
        certificate_url: Optional[str] = None,
    ) -> None:
        cert_block = (
            _divider() +
            _p("🏆 Your completion certificate has been generated and is ready to download.") +
            _btn("Download Certificate", certificate_url)
        ) if certificate_url else ""

        # Email to student
        student_body = (
            _h1("Your mentorship programme is complete! 🏆") +
            _p(f"Hi {student_name}, congratulations on completing your {total_weeks}-week <strong>{domain}</strong> mentorship with <strong>{mentor_name}</strong>.") +
            _divider() +
            _p("It has been a great journey. We hope the experience helps you in your career ahead.") +
            cert_block +
            _btn("View My LMS", f"{PLATFORM_URL}/student/lms")
        )
        send_email(
            to=student_email,
            subject=f"🎓 Congratulations! Your {domain} mentorship is complete",
            html=_base_template("Programme Complete", student_body),
        )

        # Email to mentor
        mentor_body = (
            _h1(f"Cycle with {student_name} marked complete") +
            _p(f"Hi {mentor_name}, you have successfully ended the {total_weeks}-week <strong>{domain}</strong> mentorship with <strong>{student_name}</strong>.") +
            _divider() +
            _p("Thank you for your time and guidance. The student's certificate has been generated.") +
            (cert_block if certificate_url else "") +
            _btn("View LMS", f"{PLATFORM_URL}/alumni/lms")
        )
        send_email(
            to=mentor_email,
            subject=f"Mentorship cycle with {student_name} completed",
            html=_base_template("Cycle Complete", mentor_body),
        )


# Singleton — import this everywhere
emails = _Emails()
