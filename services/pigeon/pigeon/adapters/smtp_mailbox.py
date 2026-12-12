"""SMTP adapter — builds and sends the mail described by `pigeon-mail.v1`.

Mirrors the MIME construction the legacy `smtp_send()` uses (same headers, same
`X-Pigeon` marker) so a message sent through this path is indistinguishable
from one sent by the old code.
"""
from __future__ import annotations

import email.utils
import hashlib
import mimetypes
import socket
import smtplib
from email.message import EmailMessage
from pathlib import Path

APP_NAME = "Pigeon"
APP_VERSION = "0.1.0"


class MailError(RuntimeError):
    pass


class DeliveryUnknownError(MailError):
    """The message may have been accepted before the connection disappeared."""


def recipients_of(mail: dict) -> list[str]:
    to = mail.get("to")
    if isinstance(to, str):
        recipients = [to]
    elif isinstance(to, (list, tuple)):
        recipients = [str(x) for x in to]
    else:
        recipients = []
    cc = mail.get("cc")
    if isinstance(cc, (list, tuple)):
        recipients += [str(x) for x in cc]
    elif isinstance(cc, str) and cc.strip():
        recipients.append(cc)
    return [r.strip() for r in recipients if str(r).strip()]


def attachment_facts(paths: list[dict]) -> list[dict]:
    facts = []
    for entry in paths or []:
        raw = str((entry or {}).get("path") or "").strip()
        if not raw:
            raise MailError("附件缺少 path")
        path = Path(raw)
        if not path.is_file():
            raise MailError(f"附件不存在：{path}")
        blob = path.read_bytes()
        facts.append({
            "path": path,
            "name": entry.get("name") or path.name,
            "mime": entry.get("mime") or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "data": blob,
        })
    return facts


def build_message(cfg: dict, mail: dict) -> tuple[EmailMessage, list[dict]]:
    smtp_cfg = cfg["smtp"]
    recipients = recipients_of(mail)
    if not recipients:
        raise MailError("收件人为空")
    if not str(mail.get("subject") or "").strip():
        raise MailError("主题为空")

    facts = attachment_facts(mail.get("attachments") or [])

    message = EmailMessage()
    message["From"] = email.utils.formataddr(
        (mail.get("from_name") or smtp_cfg.get("from_name") or APP_NAME, smtp_cfg["user"]))
    message["To"] = ", ".join(recipients)
    message["Subject"] = str(mail["subject"])
    message["Date"] = email.utils.formatdate(localtime=True)
    message["Message-ID"] = email.utils.make_msgid(domain=smtp_cfg["user"].split("@")[-1])
    message["X-Pigeon"] = f"{APP_VERSION} send-mail"
    if mail.get("source"):
        message["X-Pigeon-Source"] = str(mail["source"])

    text = mail.get("text") or ""
    html = mail.get("html")
    if html:
        message.set_content(text or "", charset="utf-8")
        message.add_alternative(str(html), subtype="html", charset="utf-8")
    else:
        message.set_content(text or "", charset="utf-8")

    for fact in facts:
        maintype, _, subtype = str(fact["mime"]).partition("/")
        message.add_attachment(
            fact["data"], maintype=maintype or "application", subtype=subtype or "octet-stream",
            filename=fact["name"],
        )
    return message, facts


def send(cfg: dict, message: EmailMessage, timeout: int = 60) -> None:
    smtp_cfg = cfg["smtp"]
    if smtp_cfg.get("use_ssl", True):
        server = smtplib.SMTP_SSL(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=timeout)
    else:
        server = smtplib.SMTP(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=timeout)
    try:
        if not smtp_cfg.get("use_ssl", True):
            server.starttls()
        server.login(smtp_cfg["user"], smtp_cfg["password"])
        try:
            server.send_message(message)
        except (smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError,
                ConnectionResetError, BrokenPipeError) as exc:
            # Once send_message starts, a disconnect can happen after the DATA
            # command was accepted.  Never let the caller blindly resend it.
            raise DeliveryUnknownError("SMTP 提交后连接断开，投递结果不确定") from exc
    finally:
        try:
            server.quit()
        except Exception:
            pass
