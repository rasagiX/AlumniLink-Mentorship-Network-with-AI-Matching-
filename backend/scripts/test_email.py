"""
Run this script to test SMTP email sending directly.

Usage (from backend/ directory):
  venv\\Scripts\\python scripts\\test_email.py your-test@gmail.com
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.core.config import settings

def test():
    to = sys.argv[1] if len(sys.argv) > 1 else settings.SMTP_USER
    
    print(f"SMTP_HOST:     {settings.SMTP_HOST}")
    print(f"SMTP_PORT:     {settings.SMTP_PORT}")
    print(f"SMTP_USER:     {settings.SMTP_USER}")
    print(f"SMTP_PASSWORD: {'SET (' + str(len(settings.SMTP_PASSWORD)) + ' chars)' if settings.SMTP_PASSWORD else 'NOT SET'}")
    print(f"FROM_EMAIL:    {settings.FROM_EMAIL}")
    print(f"email_enabled: {settings.email_enabled}")
    print(f"Sending test email to: {to}")
    print()

    if not settings.email_enabled:
        print("ERROR: SMTP_USER or SMTP_PASSWORD not set. Check environment variables.")
        return

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "AlumniLink — Email Test"
        msg["From"]    = settings.FROM_EMAIL or settings.SMTP_USER
        msg["To"]      = to
        msg.attach(MIMEText("<h1>Email test successful!</h1><p>AlumniLink email is working correctly.</p>", "html", "utf-8"))

        print("Connecting to SMTP server...")
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
            print("Connected. Starting TLS...")
            server.ehlo()
            server.starttls()
            print("TLS started. Logging in...")
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            print("Logged in. Sending email...")
            server.sendmail(settings.SMTP_USER, [to], msg.as_string())
            print(f"\nSUCCESS: Email sent to {to}")

    except smtplib.SMTPAuthenticationError as e:
        print(f"\nAUTH ERROR: Gmail rejected the credentials.")
        print(f"Make sure you are using an App Password (not your regular Gmail password).")
        print(f"Details: {e}")
    except smtplib.SMTPConnectError as e:
        print(f"\nCONNECT ERROR: Could not connect to {settings.SMTP_HOST}:{settings.SMTP_PORT}")
        print(f"The server may be blocking outbound port 587.")
        print(f"Details: {e}")
    except Exception as e:
        print(f"\nERROR: {type(e).__name__}: {e}")

if __name__ == "__main__":
    test()
