
import base64
from email.utils import parsedate_to_datetime

from googleapiclient.discovery import build


def create_gmail_service(credentials):
    """Create an authorized, read-only Gmail API service."""
    return build(
        "gmail",
        "v1",
        credentials=credentials,
        cache_discovery=False
    )


def decode_body(data):
    if not data:
        return ""

    decoded = base64.urlsafe_b64decode(
        data + "=" * (-len(data) % 4)
    )

    return decoded.decode("utf-8", errors="replace")


def extract_text_parts(payload):
    """Extract readable text from Gmail MIME payloads."""
    plain_parts = []
    html_parts = []

    def walk(part):
        mime_type = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data")

        if part.get("filename"):
            return

        if data and mime_type == "text/plain":
            plain_parts.append(decode_body(data))

        elif data and mime_type == "text/html":
            html_parts.append(decode_body(data))

        for child in part.get("parts", []):
            walk(child)

    walk(payload)

    if plain_parts:
        return "\n".join(plain_parts)

    if html_parts:
        from bs4 import BeautifulSoup

        return "\n".join(
            BeautifulSoup(item, "html.parser").get_text(" ", strip=True)
            for item in html_parts
        )

    return ""


def fetch_recent_emails(service, max_results=20):
    """Fetch recent inbox messages without modifying Gmail."""
    max_results = max(1, min(int(max_results), 20))

    response = service.users().messages().list(
        userId="me",
        labelIds=["INBOX"],
        maxResults=max_results
    ).execute()

    message_refs = response.get("messages", [])
    emails = []

    for reference in message_refs:
        message = service.users().messages().get(
            userId="me",
            id=reference["id"],
            format="full"
        ).execute()

        headers = {
            item["name"].lower(): item["value"]
            for item in message.get("payload", {}).get("headers", [])
        }

        body = extract_text_parts(
            message.get("payload", {})
        )

        emails.append({
            "id": message["id"],
            "sender": headers.get("from", ""),
            "subject": headers.get("subject", "(No subject)"),
            "date": headers.get("date", ""),
            "body": body
        })

    return emails
