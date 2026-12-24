"""SMTP delivery. The only module that talks to the mail server; the queue lives in modules.notifications."""
import html
import smtplib
import ssl
from email.message import EmailMessage

from ...core.crypto import decrypt_str
from ...models import EmailProviderSettings


def _connect(cfg: EmailProviderSettings, timeout: int) -> smtplib.SMTP:
    if cfg.encryption == "ssl":
        return smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=timeout, context=ssl.create_default_context())
    return smtplib.SMTP(cfg.host, cfg.port, timeout=timeout)


def _quit(server: smtplib.SMTP) -> None:
    try:
        server.quit()
    except Exception:
        pass


def reason(exc: Exception) -> str:
    """Why a message was not sent, in a sentence: smtplib's own text is a Python value ({'a@b': (550, b'...')})."""
    said = lambda code, text: f"{text.decode(errors='replace') if isinstance(text, bytes) else text} ({code})"  # noqa: E731
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "; ".join(f"The mail server refused {to}: {said(*why)}" for to, why in exc.recipients.items())
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return f"The mail server refused the sign-in details: {said(exc.smtp_code, exc.smtp_error)}"
    if isinstance(exc, smtplib.SMTPResponseException):
        return f"The mail server answered: {said(exc.smtp_code, exc.smtp_error)}"
    if isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException):
        return f"Could not reach the mail server: {exc}"
    return str(exc)


def send(cfg: EmailProviderSettings, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = f"{cfg.sender_name} <{cfg.sender_email}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    msg.add_alternative("<pre style='font-family:system-ui,sans-serif;white-space:pre-wrap'>"
                        + html.escape(body) + "</pre>", subtype="html")
    password = decrypt_str(cfg.password_encrypted) if cfg.password_encrypted else None
    server = _connect(cfg, 20)
    try:
        if cfg.encryption == "starttls":
            server.starttls(context=ssl.create_default_context())
        if cfg.username and password:
            server.login(cfg.username, password)
        server.send_message(msg)
    finally:
        _quit(server)


def test_connection(cfg: EmailProviderSettings) -> None:
    password = decrypt_str(cfg.password_encrypted) if cfg.password_encrypted else None
    server = _connect(cfg, 15)
    try:
        server.ehlo()
        if cfg.encryption == "starttls":
            server.starttls(context=ssl.create_default_context())
        if cfg.username and password:
            server.login(cfg.username, password)
    finally:
        _quit(server)
