import os
import base64
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]


def _get_service():
    token_file = os.getenv("GOOGLE_TOKEN_FILE", "token.json")
    token_file = os.path.abspath(token_file)
    if not os.path.exists(token_file):
        raise ValueError(
            f"Google token not found at {token_file}. Run OAuth setup first."
        )
    creds = Credentials.from_authorized_user_file(token_file, SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("gmail", "v1", credentials=creds)


async def list_messages(query: str = "", max_results: int = 10) -> list[dict]:
    service = _get_service()
    result = service.users().messages().list(
        userId="me", q=query, maxResults=max_results
    ).execute()
    messages = result.get("messages", [])
    enriched = []
    for msg in messages:
        data = service.users().messages().get(
            userId="me", id=msg["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {
            h["name"]: h["value"]
            for h in data.get("payload", {}).get("headers", [])
        }
        enriched.append({
            "id": data.get("id"),
            "threadId": data.get("threadId"),
            "from": headers.get("From", ""),
            "subject": headers.get("Subject", ""),
            "date": headers.get("Date", ""),
            "snippet": data.get("snippet", ""),
        })
    return enriched


async def get_message(message_id: str) -> dict:
    service = _get_service()
    data = service.users().messages().get(
        userId="me", id=message_id, format="full"
    ).execute()
    headers = {
        h["name"]: h["value"]
        for h in data.get("payload", {}).get("headers", [])
    }
    body = _extract_body(data.get("payload", {}))
    return {
        "id": data.get("id"),
        "threadId": data.get("threadId"),
        "from": headers.get("From", ""),
        "to": headers.get("To", ""),
        "subject": headers.get("Subject", ""),
        "date": headers.get("Date", ""),
        "body": body[:3000],
        "snippet": data.get("snippet", ""),
    }


async def create_draft(to: str, subject: str, body: str, cc: str = "") -> dict:
    service = _get_service()
    msg = MIMEMultipart()
    msg["to"] = to
    msg["subject"] = subject
    if cc:
        msg["cc"] = cc
    msg.attach(MIMEText(body, "plain"))
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    result = service.users().drafts().create(
        userId="me", body={"message": {"raw": raw}}
    ).execute()
    return result


async def list_drafts(max_results: int = 10) -> list[dict]:
    service = _get_service()
    result = service.users().drafts().list(
        userId="me", maxResults=max_results
    ).execute()
    return result.get("drafts", [])


async def send_draft(draft_id: str) -> dict:
    service = _get_service()
    return service.users().drafts().send(
        userId="me", body={"id": draft_id}
    ).execute()


async def get_profile() -> dict:
    service = _get_service()
    return service.users().getProfile(userId="me").execute()


def _extract_body(payload: dict) -> str:
    mime_type = payload.get("mimeType", "")
    if mime_type == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
    elif mime_type.startswith("multipart/"):
        for part in payload.get("parts", []):
            result = _extract_body(part)
            if result:
                return result
    return ""
