"""Plain-text email, two free backends, never raises into a request.

 * smtp  : Gmail + App Password. Fine locally. Render's FREE tier blocks SMTP ports.
 * brevo : HTTP API over port 443, so it also works on Render free. [verify the free quota]
With neither configured, enabled() is False and every send is skipped.
"""
import base64
import smtplib
import threading
from email.message import EmailMessage
import requests
from config import Config

ASYNC = True  # tests switch this off to run inline


def one_line(value):
    """Strip CR/LF so user-supplied text can never inject extra mail headers."""
    return " ".join(str(value).split())


def backend():
    if Config.BREVO_API_KEY and Config.MAIL_FROM:
        return "brevo"
    if Config.SMTP_USER and Config.SMTP_APP_PASSWORD:
        return "smtp"
    return None


def enabled():
    return backend() is not None


def _send_smtp(to, subject, body, attachments=()):
    msg = EmailMessage()
    msg["From"] = f"{one_line(Config.MAIL_FROM_NAME)} <{Config.MAIL_FROM or Config.SMTP_USER}>"
    msg["To"] = to
    msg["Subject"] = one_line(subject)
    msg.set_content(body)
    for a in attachments:
        main, sub = a["mimetype"].split("/")
        msg.add_attachment(a["content"], maintype=main, subtype=sub, filename=a["filename"], params=a.get("params") or {})
    with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=15) as s:
        s.starttls()
        s.login(Config.SMTP_USER, Config.SMTP_APP_PASSWORD)
        s.send_message(msg)


def _send_brevo(to, subject, body, attachments=()):
    r = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": Config.BREVO_API_KEY, "accept": "application/json"},
        json={
            "sender": {"name": one_line(Config.MAIL_FROM_NAME), "email": Config.MAIL_FROM},
            "to": [{"email": to}],
            "subject": one_line(subject),
            "textContent": body,
            **({"attachment": [{"name": a["filename"], "content": base64.b64encode(a["content"]).decode()} for a in attachments]} if attachments else {}),
        },
        timeout=15,
    )
    r.raise_for_status()


def _deliver(to, subject, body, attachments=()):
    (_send_brevo if backend() == "brevo" else _send_smtp)(to, subject, body, attachments)


def send_email(to, subject, body, on_done=None, attachments=()):
    """Queue an email. attachments: [{"filename", "content": bytes, "mimetype", "params"}]. Returns False if email is not configured. on_done(ok) is called after."""
    if not enabled() and Config.DEV_LOG_EMAILS:
        print(f"[DEV EMAIL] to={to}\nsubject={one_line(subject)}\n{body}\n[/DEV EMAIL]", flush=True)
    if not enabled() or not to:
        return False

    def job():
        try:
            _deliver(to, subject, body, attachments) if attachments else _deliver(to, subject, body)
            ok = True
        except Exception as e:  # never log the password/key, only the error type
            print("email failed:", type(e).__name__)
            ok = False
        if on_done:
            try:
                on_done(ok)
            except Exception as e:
                print("email callback failed:", type(e).__name__)

    if ASYNC:
        threading.Thread(target=job, daemon=True).start()
    else:
        job()
    return True
