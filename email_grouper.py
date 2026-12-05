import re
from difflib import SequenceMatcher

from gmail_reader import Email

_PREFIX = re.compile(r"^\s*((re|fw|fwd|ตอบกลับ|ส่งต่อ)\s*:\s*)+", re.IGNORECASE)
_MONTHS = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_PATTERNS = [
    rf"\b(on\s+)?\d{{1,2}}(st|nd|rd|th)?\s+{_MONTHS}\s*,?\s*\d{{4}}",
    rf"\b(on\s+)?{_MONTHS}\s+\d{{1,2}}(st|nd|rd|th)?\s*,?\s*\d{{4}}",
    r"\b(on\s+)?\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}",
]

SIMILARITY_THRESHOLD = 0.85


def _strip_dates(subject: str) -> str:
    s = _PREFIX.sub("", subject)
    for pat in _DATE_PATTERNS:
        s = re.sub(pat, " ", s, flags=re.IGNORECASE)
    s = re.sub(r"[()\[\]]", " ", s)
    return re.sub(r"\s+", " ", s).strip(" ,-:")


def normalize_subject(subject: str) -> str:
    s = _strip_dates(subject).lower()
    s = re.sub(r"\s+(for|-|–|:)\s+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def position_from_subject(subject: str) -> str:
    s = _strip_dates(subject)
    m = re.search(r"(?:\bfor\s+|\s[-–:]\s*)(.+)$", s, re.IGNORECASE)
    return re.sub(r"\s+", " ", (m.group(1) if m else s)).strip(" ,-:")


def group_emails(emails: list[Email]) -> dict[str, list[Email]]:
    groups: list[tuple[str, str, list[Email]]] = []
    for e in emails:
        key = normalize_subject(e.subject)
        for gkey, _, members in groups:
            if SequenceMatcher(None, key, gkey).ratio() >= SIMILARITY_THRESHOLD:
                members.append(e)
                break
        else:
            groups.append((key, position_from_subject(e.subject), [e]))
    return {label: members for _, label, members in groups}
