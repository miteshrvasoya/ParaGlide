"""Email for confirming an address and resetting a password, through any SMTP server.

AIRHAIL_SMTP_URL (smtp://user:password@host:587, or smtps://...:465), AIRHAIL_MAIL_FROM and
AIRHAIL_PUBLIC_URL (the address people reach this server at; links are never built from what a
request claims). Without all three, nothing is sent and neither feature is offered."""

from __future__ import annotations

import smtplib
import ssl
import threading
from email.message import EmailMessage
from urllib.parse import unquote, urlsplit


class Mail:
    def __init__(self, settings, log=print):
        self.settings, self.log = settings, log

    @property
    def on(self) -> bool:
        s = self.settings
        return bool(s.smtp_url and s.mail_from and s.public_url)

    def link(self, page: str, token: str) -> str:
        # After "#", so the token never reaches a server log.
        return f"{self.settings.public_url.rstrip('/')}/portal/{page}/#{token}"

    def send(self, to: str, subject: str, text: str) -> None:
        """In the background: a slow mail server must not slow a request, or show who has an account."""
        threading.Thread(target=self._deliver, args=(to, subject, text), daemon=True).start()

    def _deliver(self, to: str, subject: str, text: str) -> None:
        try:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = self.settings.mail_from, to, subject
            m.set_content(text)
            u = urlsplit(self.settings.smtp_url)
            context = ssl.create_default_context()
            if u.scheme == "smtps":
                smtp = smtplib.SMTP_SSL(u.hostname, u.port or 465, timeout=20, context=context)
            else:
                smtp = smtplib.SMTP(u.hostname, u.port or 587, timeout=20)
            with smtp:
                if u.scheme != "smtps" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
                    smtp.starttls(context=context)
                if u.username:
                    smtp.login(unquote(u.username), unquote(u.password or ""))
                smtp.send_message(m)
        except Exception as e:                  # never the address or the link in the log
            self.log(f"Email could not be sent ({type(e).__name__}).")
