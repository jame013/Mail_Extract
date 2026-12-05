import os
import re
from datetime import datetime
from functools import cache
from html import unescape
from html.parser import HTMLParser

from pydantic import BaseModel, Field

from gmail_reader import Email

GEMINI_MODEL_DEFAULT = "gemini-3.8-flash"


class Interview(BaseModel):
    candidate_name: str = Field(description="ชื่อ-นามสกุลผู้สมัคร")
    position: str = Field(description="ตำแหน่งที่สมัคร")
    datetime_iso: str = Field(description="วันเวลาสัมภาษณ์ รูปแบบ YYYY-MM-DDTHH:MM หรือ YYYY-MM-DD ถ้าอีเมลไม่ระบุเวลา")


class InterviewList(BaseModel):
    interviews: list[Interview]


SYSTEM_PROMPT = """You extract interview schedules from recruitment emails.
The input may contain several emails separated by "===== EMAIL n =====" lines; read each one
and use that email's own subject when a value is missing from its body.
Return every candidate in the email (a schedule table, a list, or a single invitation letter):
candidate name, position, and interview date/time. If the body and subject disagree on the date, trust the body.
If no time is given, set datetime_iso to the date only (YYYY-MM-DD). Use the 24-hour clock for datetime_iso.
Do not invent candidates; if the email has no schedule, return an empty list."""


@cache
def _get_gemini():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    from google import genai
    from google.genai import types

    print("🤖 ใช้ Gemini อ่านอีเมล")
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(
                attempts=4, initial_delay=2.0, max_delay=20.0,
                http_status_codes=[500, 502, 503, 504],
            ),
        ),
    )


def _extract_with_gemini(client, emails: list[Email]) -> list[Interview]:
    from google.genai import types

    contents = "\n\n".join(
        f"===== EMAIL {i} =====\nSubject: {e.subject}\nDate: {e.date}\n\n{e.body}"
        for i, e in enumerate(emails, 1)
    )
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL") or GEMINI_MODEL_DEFAULT,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=InterviewList,
            temperature=0,
        ),
    )
    parsed = response.parsed
    if parsed is None:
        if not response.text:
            raise RuntimeError("Gemini ไม่ตอบกลับ")
        parsed = InterviewList.model_validate_json(response.text)
    return parsed.interviews


def _quota_message(e) -> str:
    for d in (e.details or {}).get("error", {}).get("details", []):
        for v in d.get("violations", []):
            if "PerDay" in v.get("quotaId", ""):
                return f"โควต้ารายวันของ free tier หมดแล้ว ({v.get('quotaValue')} ครั้ง/วัน/โมเดล)"
    return "เกินโควต้า/อัตราการเรียกของ free tier"


_ai_disabled = False


def _extract_with_ai(emails: list[Email], group_name: str) -> list[Interview] | None:
    global _ai_disabled
    client = _get_gemini()
    if client is None or _ai_disabled:
        return None

    from google.genai import errors
    try:
        return _extract_with_gemini(client, emails)
    except errors.ClientError as e:
        _ai_disabled = True
        reason = _quota_message(e) if e.code == 429 else (e.message or str(e))
        print(f"⚠️  ใช้ Gemini ไม่ได้: {reason}\n    -> เปลี่ยนไปใช้ตัวอ่านแบบกฎ (fallback) แทน")
    except (errors.APIError, RuntimeError, ValueError) as e:
        print(f"⚠️  Gemini อ่านกลุ่ม {group_name!r} ไม่สำเร็จ ({type(e).__name__}: {e}) -> ใช้ fallback")
    except Exception as e:
        _ai_disabled = True
        print(f"⚠️  เชื่อมต่อ Gemini ไม่ได้ ({type(e).__name__}: {e})\n    -> เปลี่ยนไปใช้ตัวอ่านแบบกฎ (fallback) แทน")
    return None


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, _attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


_HEADER_KEYS = {
    "name": ("name", "candidate", "ชื่อ", "ผู้สมัคร"),
    "position": ("position", "role", "ตำแหน่ง"),
    "date": ("date", "วันที่"),
    "time": ("time", "เวลา"),
}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_RE = re.compile(
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\s*,?\s*\d{{4}}"
    rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s*\d{{4}}"
    r"|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"(\d{1,2})[:.](\d{2})\s*(am|pm)?|(\d{1,2})\s*(am|pm)", re.IGNORECASE)
_DATE_FORMATS = ["%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%Y-%m-%d", "%d/%m/%Y"]
_NAME_RE = re.compile(r"(?:Dear|เรียน)\s+(?:Khun|K\.|Mr\.?|Mrs\.?|Ms\.?|Miss|คุณ)?\s*([^,\n<]+)", re.IGNORECASE)
_POSITION_RE = re.compile(r"(?:for|as)\s+(?:the\s+|an?\s+)?(.+?)\s+(?:position|role)\b", re.IGNORECASE)


def _parse_date(text: str) -> str | None:
    m = _DATE_RE.search(text)
    if not m:
        return None
    d = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", m.group(0), flags=re.IGNORECASE)
    d = re.sub(r"\s+", " ", d.replace(",", " ")).strip()
    d = re.sub(r"\bSept\b", "Sep", d, flags=re.IGNORECASE)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(d, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_time(text: str) -> str | None:
    m = _TIME_RE.search(text)
    if not m:
        return None
    if m.group(4):
        hh, mm, ampm = int(m.group(4)), 0, m.group(5)
    else:
        hh, mm, ampm = int(m.group(1)), int(m.group(2)), m.group(3)
    ampm = (ampm or "").lower()
    if ampm == "pm" and hh < 12:
        hh += 12
    elif ampm == "am" and hh == 12:
        hh = 0
    if hh > 23 or mm > 59:
        return None
    return f"{hh:02d}:{mm:02d}"


def _to_iso(date: str | None, time: str | None) -> str:
    if not date:
        return "9999-12-31"
    return f"{date}T{time}" if time else date


def _extract_from_table(email: Email, default_position: str) -> list[Interview]:
    p = _TableParser()
    p.feed(email.body)
    if len(p.rows) < 2:
        return []
    header = [h.lower() for h in p.rows[0]]
    col: dict[str, int] = {}
    for key, words in _HEADER_KEYS.items():
        for i, h in enumerate(header):
            if any(w in h for w in words) and i not in col.values():
                col[key] = i
                break
    if "name" not in col:
        return []

    out = []
    for row in p.rows[1:]:
        get = lambda k: row[col[k]] if k in col and col[k] < len(row) else ""
        date_text, time_text = get("date"), get("time")
        out.append(Interview(
            candidate_name=get("name"),
            position=get("position") or default_position,
            datetime_iso=_to_iso(
                _parse_date(date_text) or _parse_date(email.subject),
                _parse_time(time_text) or _parse_time(date_text),
            ),
        ))
    return out


def _field(text: str, *labels: str) -> str:
    for label in labels:
        m = re.search(rf"^\s*{label}\s*[:：]\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip()
    return ""


def _extract_from_letter(email: Email, default_position: str) -> list[Interview]:
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", email.body)
    text = unescape(re.sub(r"<[^>]+>", "", text))
    name_m = _NAME_RE.search(text)
    if not name_m:
        return []

    position = default_position
    pos_m = _POSITION_RE.search(text)
    if pos_m:
        phrase = re.sub(r"\s+", " ", pos_m.group(1)).strip()
        if default_position.lower() not in phrase.lower():
            position = re.split(r"\b(?:the|for|in|of)\s+", phrase, flags=re.IGNORECASE)[-1]

    date = _parse_date(_field(text, "Date", "วันที่")) or _parse_date(text) or _parse_date(email.subject)
    time = _parse_time(_field(text, "Time", "เวลา"))
    return [Interview(
        candidate_name=re.sub(r"\s+", " ", name_m.group(1)).strip(),
        position=position,
        datetime_iso=_to_iso(date, time),
    )]


def _extract_fallback(email: Email, default_position: str) -> list[Interview]:
    return _extract_from_table(email, default_position) or _extract_from_letter(email, default_position)


def _sort_key(r: Interview):
    date, _, time = r.datetime_iso.partition("T")
    return (date, time or "99:99", r.candidate_name)


def extract_interviews(emails: list[Email], default_position: str) -> list[Interview]:
    rows = _extract_with_ai(emails, default_position)
    if rows is None:
        rows = [r for e in emails for r in _extract_fallback(e, default_position)]

    unique = {(r.candidate_name.strip().lower(), r.datetime_iso): r for r in rows}
    return sorted(unique.values(), key=_sort_key)


def format_summary(group_name: str, interviews: list[Interview]) -> str:
    lines = [f"📋 สรุปตารางสัมภาษณ์: {group_name}", f"รวม {len(interviews)} คน", ""]
    current_day = None
    for i, r in enumerate(interviews, 1):
        date, _, time = r.datetime_iso.partition("T")
        try:
            day = datetime.strptime(date, "%Y-%m-%d").strftime("%a %d %b %Y")
        except ValueError:
            day = "ไม่ระบุวัน"
        if day != current_day:
            lines.append(f"📅 {day}")
            current_day = day
        lines.append(f"  {i}. {time or 'ไม่ระบุเวลา'}  {r.candidate_name} — {r.position}")
    return "\n".join(lines)
