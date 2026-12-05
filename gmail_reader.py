import base64
import os
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"


@dataclass
class Email:
    subject: str
    date: str
    body: str


def _get_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(
                    f"ไม่พบ {CREDENTIALS_FILE} — ดาวน์โหลด OAuth client (Desktop app) "
                    "จาก Google Cloud Console แล้ววางไว้ในโฟลเดอร์นี้"
                )
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str:
    found: dict[str, str] = {}

    def walk(part: dict):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime in ("text/html", "text/plain") and mime not in found:
            found[mime] = _decode(data)
        for p in part.get("parts", []) or []:
            walk(p)

    walk(payload)
    return found.get("text/html") or found.get("text/plain") or ""


def fetch_emails(query: str, max_results: int = 50) -> list[Email]:
    service = _get_service()
    resp = service.users().messages().list(userId="me", q=query, maxResults=max_results).execute()

    emails: list[Email] = []
    for ref in resp.get("messages", []):
        msg = service.users().messages().get(userId="me", id=ref["id"], format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
        date = headers.get("date", "")
        try:
            date = parsedate_to_datetime(date).isoformat()
        except (TypeError, ValueError):
            pass
        emails.append(Email(subject=headers.get("subject", ""), date=date, body=_extract_body(msg["payload"])))
    return emails
