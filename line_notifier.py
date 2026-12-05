import re

import requests

PUSH_URL = "https://api.line.me/v2/bot/message/push"
MAX_TEXT = 5000
MAX_MESSAGES_PER_PUSH = 5


def _chunks(text: str, size: int = MAX_TEXT) -> list[str]:
    parts, buf = [], ""
    for line in text.splitlines(keepends=True):
        if len(buf) + len(line) > size:
            parts.append(buf)
            buf = ""
        buf += line
    if buf:
        parts.append(buf)
    return parts


_RECIPIENT_RE = re.compile(r"^[UCR][0-9a-f]{32}$")


def send_line_message(text: str, token: str, recipients: list[str]) -> None:
    bad = [r for r in recipients if not _RECIPIENT_RE.match(r)]
    if bad:
        raise ValueError(
            f"LINE_TO ไม่ถูกต้อง: {bad} — ต้องเป็น userId (ขึ้นต้นด้วย U ยาว 33 ตัว) หรือ groupId (ขึ้นต้นด้วย C) "
            "ไม่ใช่ Channel ID; ดู userId ของตัวเองได้ที่ LINE Developers Console > Basic settings > Your user ID"
        )
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    messages = [{"type": "text", "text": c} for c in _chunks(text)]
    for to in recipients:
        for i in range(0, len(messages), MAX_MESSAGES_PER_PUSH):
            resp = requests.post(
                PUSH_URL,
                headers=headers,
                json={"to": to, "messages": messages[i : i + MAX_MESSAGES_PER_PUSH]},
                timeout=15,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"LINE push ไปที่ {to} ไม่สำเร็จ ({resp.status_code}): {resp.text}")
