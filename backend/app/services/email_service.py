"""Email delivery service supporting Gmail SMTP (STARTTLS) and Brevo HTTPS API."""

from contextlib import contextmanager
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import html
import json
import logging
import smtplib
import ssl
from typing import Optional
import urllib.error
import urllib.request

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"
BREVO_ACCOUNT_URL = "https://api.brevo.com/v3/account"

_PLACEHOLDER_VALUES = {
    "",
    "your-gmail-address@gmail.com",
    "your-16-char-google-app-password",
    "replace-with-gmail",
    "replace-with-app-password",
    "your-brevo-api-key",
    "your-verified-sender@example.com",
    "replace-with-brevo-api-key",
}


class EmailDeliveryError(Exception):
    """Raised when email provider is not configured or real email delivery fails."""


def _active_email_provider() -> str:
    cfg = get_settings()
    return (getattr(cfg, "EMAIL_PROVIDER", "smtp") or "smtp").strip().lower()


def is_brevo_configured() -> bool:
    """Return True when Brevo API key and verified sender email are configured."""
    cfg = get_settings()
    api_key = (getattr(cfg, "BREVO_API_KEY", "") or "").strip()
    sender_email = (getattr(cfg, "BREVO_SENDER_EMAIL", "") or "").strip()
    if api_key.lower() in _PLACEHOLDER_VALUES or sender_email.lower() in _PLACEHOLDER_VALUES:
        return False
    if "@" not in sender_email:
        return False
    return True


def is_smtp_configured() -> bool:
    """Return True when the active email provider ('smtp' or 'brevo') is configured."""
    provider = _active_email_provider()
    if provider == "brevo":
        return is_brevo_configured()
    if provider != "smtp":
        return False

    cfg = get_settings()
    host = (cfg.SMTP_HOST or "").strip()
    email = (cfg.SMTP_EMAIL or "").strip()
    password = (cfg.SMTP_APP_PASSWORD or "").strip()
    port = int(cfg.SMTP_PORT or 0)
    if not host or port <= 0:
        return False
    if email.lower() in _PLACEHOLDER_VALUES or password.lower() in _PLACEHOLDER_VALUES:
        return False
    return True


def build_password_reset_otp_email(
    *,
    recipient_name: str,
    otp_code: str,
    expiry_minutes: int = 5,
) -> tuple[str, str, str]:
    """Build BloodConnect-branded HTML and plain-text OTP email content."""
    safe_name = html.escape((recipient_name or "User").strip() or "User")
    safe_otp = html.escape(otp_code.strip())
    subject = f"{safe_otp} is your BloodConnect password reset code"

    text_body = (
        f"Hello {recipient_name or 'User'},\n\n"
        "We received a request to reset your BloodConnect account password.\n\n"
        f"Your 6-digit verification code is: {otp_code}\n\n"
        f"This code expires in {expiry_minutes} minutes and can only be used once.\n\n"
        "Security notice: Never share this code with anyone. BloodConnect staff will never ask for your OTP.\n"
        "If you did not request a password reset, you can safely ignore this email — your password will remain unchanged.\n\n"
        "BloodConnect — Donate • Connect • Save Lives\n"
    )

    html_body = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>BloodConnect Password Reset Code</title>
</head>
<body style="margin:0;padding:0;background-color:#f8fafc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1e293b;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f8fafc;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e2e8f0;box-shadow:0 4px 16px rgba(15,23,42,0.06);">
          <tr>
            <td style="background:linear-gradient(135deg,#7f1d1d 0%,#dc2626 100%);padding:28px 32px;text-align:center;">
              <div style="display:inline-block;padding:6px 14px;border-radius:999px;background-color:rgba(255,255,255,0.14);color:#fecaca;font-size:11px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;margin-bottom:10px;">
                Account Security Verification
              </div>
              <h1 style="margin:0;font-size:26px;font-weight:800;letter-spacing:-0.4px;color:#ffffff;">
                Blood<span style="color:#fecaca;">Connect</span>
              </h1>
              <p style="margin:6px 0 0;font-size:12px;letter-spacing:1.2px;text-transform:uppercase;color:#fee2e2;font-weight:600;">
                Donate &bull; Connect &bull; Save Lives
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <p style="margin:0 0 16px;font-size:16px;line-height:1.5;color:#0f172a;">
                Hello <strong>{safe_name}</strong>,
              </p>
              <p style="margin:0 0 24px;font-size:15px;line-height:1.6;color:#475569;">
                We received a request to reset the password for your BloodConnect account. Enter the 6-digit verification code below on the verification screen to continue:
              </p>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 24px;">
                <tr>
                  <td align="center" style="background-color:#fef2f2;border:2px dashed #fca5a5;border-radius:14px;padding:22px 16px;">
                    <div style="font-size:11px;font-weight:700;letter-spacing:1.5px;text-transform:uppercase;color:#991b1b;margin-bottom:8px;">
                      One-Time Verification Code
                    </div>
                    <div style="font-family:'SFMono-Regular',Consolas,'Liberation Mono',Menlo,monospace;font-size:36px;font-weight:800;letter-spacing:10px;color:#b91c1c;padding-left:10px;">
                      {safe_otp}
                    </div>
                    <div style="margin-top:10px;font-size:13px;font-weight:600;color:#7f1d1d;">
                      Expires in {expiry_minutes} minutes &bull; Single-use only
                    </div>
                  </td>
                </tr>
              </table>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 20px;">
                <tr>
                  <td style="background-color:#fffbeb;border-left:4px solid #f59e0b;border-radius:8px;padding:14px 16px;">
                    <p style="margin:0;font-size:13px;line-height:1.5;color:#92400e;">
                      <strong>Security Warning:</strong> Never share this code with anyone. BloodConnect staff will never ask you for your OTP or password. If you did not request a password reset, please ignore this email—your account remains secure.
                    </p>
                  </td>
                </tr>
              </table>
              <p style="margin:0;font-size:13px;line-height:1.6;color:#64748b;">
                Having trouble? You can request a fresh verification code from the recovery screen after the 60-second cooldown period.
              </p>
            </td>
          </tr>
          <tr>
            <td style="background-color:#f8fafc;border-top:1px solid #e2e8f0;padding:18px 32px;text-align:center;">
              <p style="margin:0;font-size:12px;color:#64748b;">
                This is an automated security message from <strong>BloodConnect</strong>. Please do not reply to this email.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return subject, html_body, text_body


@contextmanager
def _connect_and_authenticate():
    """Open an authenticated Gmail SMTP connection using STARTTLS."""
    if not is_smtp_configured():
        raise EmailDeliveryError("Password reset email service is not configured.")

    cfg = get_settings()
    smtp_host = cfg.SMTP_HOST.strip()
    smtp_port = int(cfg.SMTP_PORT)
    smtp_email = cfg.SMTP_EMAIL.strip()
    smtp_password = cfg.SMTP_APP_PASSWORD.strip()
    timeout = int(cfg.SMTP_TIMEOUT_SECONDS or 15)

    with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
        server.ehlo()
        if cfg.SMTP_USE_TLS:
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        server.login(smtp_email, smtp_password)
        yield server


def _brevo_request(url: str, *, method: str = "GET", payload: Optional[dict] = None) -> None:
    """Execute an authenticated HTTPS request to Brevo's v3 API without logging secrets."""
    if not is_brevo_configured():
        raise EmailDeliveryError("Password reset email service is not configured.")

    cfg = get_settings()
    api_key = cfg.BREVO_API_KEY.strip()
    timeout = int(getattr(cfg, "BREVO_TIMEOUT_SECONDS", 15) or 15)
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "api-key": api_key,
        "Accept": "application/json",
    }
    if body_bytes is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
    ssl_ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code >= 400:
                logger.error("Brevo API returned HTTP %s.", status_code)
                raise EmailDeliveryError("Unable to send verification email at this time.")
    except EmailDeliveryError:
        raise
    except urllib.error.HTTPError as exc:
        logger.error("Brevo API HTTP error (%s).", exc.code)
        if exc.code in (401, 403):
            raise EmailDeliveryError("Unable to authenticate with email server.") from exc
        raise EmailDeliveryError("Unable to send verification email at this time.") from exc
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        logger.error("Brevo API request failed (%s).", type(exc).__name__)
        raise EmailDeliveryError("Unable to send verification email at this time.") from exc


def verify_smtp_connection() -> None:
    """Verify active email provider connectivity and authentication without sending an email."""
    provider = _active_email_provider()
    if provider == "brevo":
        _brevo_request(BREVO_ACCOUNT_URL, method="GET")
        return
    if provider != "smtp":
        raise EmailDeliveryError("Password reset email service is not configured.")

    try:
        with _connect_and_authenticate() as server:
            server.noop()
    except EmailDeliveryError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP authentication failed (%s).", type(exc).__name__)
        raise EmailDeliveryError("Unable to authenticate with email server.") from exc
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        logger.error("SMTP connection check failed (%s).", type(exc).__name__)
        raise EmailDeliveryError("Unable to send verification email at this time.") from exc


def send_email(
    *,
    recipient_email: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> None:
    """Send an email synchronously via the configured provider ('smtp' or 'brevo')."""
    if not is_smtp_configured():
        raise EmailDeliveryError("Password reset email service is not configured.")

    provider = _active_email_provider()
    cfg = get_settings()

    if provider == "brevo":
        sender_email = cfg.BREVO_SENDER_EMAIL.strip()
        sender_name = (getattr(cfg, "BREVO_SENDER_NAME", "") or cfg.SMTP_FROM_NAME or "BloodConnect").strip()
        payload = {
            "sender": {"name": sender_name, "email": sender_email},
            "to": [{"email": recipient_email}],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text_body,
        }
        _brevo_request(BREVO_SEND_URL, method="POST", payload=payload)
        return

    smtp_email = cfg.SMTP_EMAIL.strip()
    from_name = (cfg.SMTP_FROM_NAME or "BloodConnect").strip()

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = f"{from_name} <{smtp_email}>"
    message["To"] = recipient_email
    message.attach(MIMEText(text_body, "plain", "utf-8"))
    message.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with _connect_and_authenticate() as server:
            server.sendmail(smtp_email, [recipient_email], message.as_string())
    except EmailDeliveryError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP authentication failed (%s).", type(exc).__name__)
        raise EmailDeliveryError("Unable to authenticate with email server.") from exc
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        logger.error("SMTP delivery failed (%s).", type(exc).__name__)
        raise EmailDeliveryError("Unable to send verification email at this time.") from exc


def send_password_reset_otp_email(
    *,
    recipient_email: str,
    recipient_name: str,
    otp_code: str,
    expiry_minutes: int = 5,
) -> None:
    """Render and deliver the BloodConnect OTP email via real Gmail SMTP."""
    subject, html_body, text_body = build_password_reset_otp_email(
        recipient_name=recipient_name,
        otp_code=otp_code,
        expiry_minutes=expiry_minutes,
    )
    send_email(
        recipient_email=recipient_email,
        subject=subject,
        html_body=html_body,
        text_body=text_body,
    )
