from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


class MailConfigError(ValueError):
    pass


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise MailConfigError(f"Required environment variable is missing: {name}")
    return value


def recipients_from_env() -> tuple[str, ...]:
    recipients = tuple(item.strip() for item in _required_env("EMAIL_TO").split(",") if item.strip())
    if not recipients:
        raise MailConfigError("EMAIL_TO does not contain a recipient")
    return recipients


def send_gmail(subject: str, text_body: str, html_body: str) -> None:
    sender = _required_env("GMAIL_ADDRESS")
    password = _required_env("GMAIL_APP_PASSWORD")
    recipients = recipients_from_env()
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(sender, password)
        smtp.send_message(message)
