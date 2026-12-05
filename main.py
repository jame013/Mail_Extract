import argparse
import json
import os
import sys

from dotenv import load_dotenv

from email_grouper import group_emails
from gmail_reader import Email, fetch_emails
from line_notifier import send_line_message
from summarizer import extract_interviews, format_summary

DEFAULT_QUERY = 'subject:"Interview Appointment" newer_than:30d'


def load_demo_emails(path: str = "sample_emails.json") -> list[Email]:
    with open(path, encoding="utf-8") as f:
        return [Email(**e) for e in json.load(f)]


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default=os.getenv("GMAIL_QUERY", DEFAULT_QUERY), help="Gmail search query")
    ap.add_argument("--max", type=int, default=50, help="จำนวนอีเมลสูงสุดที่อ่าน")
    ap.add_argument("--demo", action="store_true", help="ใช้อีเมลตัวอย่างจาก sample_emails.json")
    ap.add_argument("--dry-run", action="store_true", help="พิมพ์สรุปอย่างเดียว ไม่ส่ง LINE")
    args = ap.parse_args()

    emails = load_demo_emails() if args.demo else fetch_emails(args.query, args.max)
    print(f"อ่านอีเมลได้ {len(emails)} ฉบับ")
    if not emails:
        return 0

    groups = group_emails(emails)
    print(f"จัดได้ {len(groups)} กลุ่ม: {', '.join(groups)}\n")

    summaries = []
    for name, members in groups.items():
        interviews = extract_interviews(members, default_position=name)
        if not interviews:
            print(f"⚠️  กลุ่ม {name}: อ่านรายชื่อผู้สมัครไม่ได้เลย จึงข้ามการส่งกลุ่มนี้")
            continue
        summaries.append(format_summary(name, interviews))

    for s in summaries:
        print(s, end="\n\n")

    if not summaries:
        print("ไม่มีสรุปที่จะส่ง")
        return 1

    if args.dry_run:
        print("(dry-run: ไม่ได้ส่ง LINE)")
        return 0

    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
    recipients = [r.strip() for r in os.getenv("LINE_TO", "").split(",") if r.strip()]
    if not token or not recipients:
        print("ยังไม่ได้ตั้งค่า LINE_CHANNEL_ACCESS_TOKEN / LINE_TO ใน .env", file=sys.stderr)
        return 1

    for s in summaries:
        send_line_message(s, token, recipients)
    print(f"ส่ง LINE แล้ว {len(summaries)} สรุป ไปยัง {len(recipients)} ผู้รับ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
