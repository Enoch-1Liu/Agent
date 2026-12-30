from __future__ import annotations

from dataclasses import dataclass
import email
from email.header import decode_header
import imaplib
import os
import ssl


@dataclass
class NormalizedEmail:
    source: str
    uid: str
    sender: str
    subject: str
    body: str
    received_at: str


def _decode_mime_words(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded: list[str] = []
    for part, charset in parts:
        if isinstance(part, bytes):
            decoded.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(part)
    return "".join(decoded).strip()


def _extract_text_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = (part.get("Content-Disposition") or "").lower()
            if content_type == "text/plain" and "attachment" not in disposition:
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace").strip()
        return ""

    payload = msg.get_payload(decode=True)
    if isinstance(payload, bytes):
        charset = msg.get_content_charset() or "utf-8"
        return payload.decode(charset, errors="replace").strip()
    return str(msg.get_payload() or "").strip()


def connect_gmail_imap(
    host: str | None = None,
    port: int | None = None,
    email_address: str | None = None,
    app_password: str | None = None,
) -> imaplib.IMAP4_SSL:
    host = host or os.getenv("EMAIL_IMAP_HOST", "imap.gmail.com")
    port = port or int(os.getenv("EMAIL_IMAP_PORT", "993"))
    email_address = email_address or os.getenv("EMAIL_ADDRESS", "")
    app_password = (app_password or os.getenv("EMAIL_APP_PASSWORD", "")).replace(" ", "")

    if not email_address or not app_password:
        raise ValueError("EMAIL_ADDRESS and EMAIL_APP_PASSWORD are required for Gmail IMAP.")

    client = imaplib.IMAP4_SSL(host=host, port=port, ssl_context=ssl.create_default_context())
    client.login(email_address, app_password)
    return client


def count_unread_inbox(client: imaplib.IMAP4_SSL) -> int:
    status, _ = client.select("INBOX", readonly=True)
    if status != "OK":
        raise RuntimeError("Failed to select INBOX.")
    status, data = client.search(None, "UNSEEN")
    if status != "OK" or not data or not data[0]:
        return 0
    return len(data[0].split())


def fetch_unread_emails(limit: int = 25) -> list[NormalizedEmail]:
    client = connect_gmail_imap()
    try:
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Failed to select INBOX.")

        status, data = client.uid("SEARCH", None, "UNSEEN")
        if status != "OK" or not data or not data[0]:
            return []

        uids = data[0].split()[-limit:]
        results: list[NormalizedEmail] = []

        for uid in uids:
            fetch_status, msg_data = client.uid("FETCH", uid, "(RFC822)")
            if fetch_status != "OK" or not msg_data:
                continue

            raw_bytes: bytes | None = None
            for item in msg_data:
                if isinstance(item, tuple) and isinstance(item[1], bytes):
                    raw_bytes = item[1]
                    break
            if not raw_bytes:
                continue

            parsed = email.message_from_bytes(raw_bytes)
            results.append(
                NormalizedEmail(
                    source="gmail_imap",
                    uid=uid.decode("ascii", errors="replace"),
                    sender=_decode_mime_words(parsed.get("From")),
                    subject=_decode_mime_words(parsed.get("Subject")),
                    body=_extract_text_body(parsed),
                    received_at=_decode_mime_words(parsed.get("Date")),
                )
            )
        return results
    finally:
        try:
            client.logout()
        except Exception:
            pass


def apply_gmail_label(uid: str, label: str) -> None:
    """Apply a Gmail label (supports nested labels like 'Courses/MATH 240')."""
    client = connect_gmail_imap()
    try:
        status, _ = client.select("INBOX", readonly=False)
        if status != "OK":
            raise RuntimeError("Failed to select INBOX for labeling.")

        safe_label = label.replace('"', "").strip()
        status, _ = client.uid("STORE", uid, "+X-GM-LABELS", f'("{safe_label}")')
        if status != "OK":
            raise RuntimeError(f"Failed to apply label '{safe_label}' to UID {uid}.")
    finally:
        try:
            client.logout()
        except Exception:
            pass

if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    conn = connect_gmail_imap()
    try:
        unread = count_unread_inbox(conn)
        print(f"Connected to Gmail! Unread INBOX messages: {unread}")
        for item in fetch_unread_emails(limit=5):
            print(f"- [{item.received_at}] {item.sender}: {item.subject}")
    finally:
        conn.logout()