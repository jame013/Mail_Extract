# AI Assistant สรุปอีเมลนัดสัมภาษณ์ → LINE

อ่านอีเมลนัดสัมภาษณ์จาก Gmail → จัดกลุ่มตาม Subject ที่เหมือนกันบางส่วน → ใช้ Gemini ดึงตาราง
(ชื่อผู้สมัคร, ตำแหน่ง, วันเวลา) มารวมกัน เรียงจากวันเวลาที่เร็วที่สุดไปช้าที่สุด → ส่งสรุปเข้า LINE

```
Gmail API ──> gmail_reader.py ──> email_grouper.py ──> summarizer.py ──> line_notifier.py ──> LINE
              (ดึงอีเมล)          (จัดกลุ่ม subject)    (Gemini อ่าน+เรียง)    (Messaging API)
```

## Install

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # แล้วใส่ค่าใน .env
```

1. **Gmail API**: Google Cloud Console → เปิด Gmail API → สร้าง OAuth Client ID (Desktop app)
   → ดาวน์โหลดเป็น `credentials.json` วางในโฟลเดอร์นี้ (รันครั้งแรกจะเปิดเบราว์เซอร์ให้ล็อกอิน)
2. **Gemini** (มี free tier): สร้าง key ที่ https://aistudio.google.com/apikey → ใส่ `GEMINI_API_KEY`
   (ไม่บังคับ: `GEMINI_MODEL` ค่าเริ่มต้น `gemini-3.8-flash`)
   ถ้าไม่มี key หรือ Gemini error จะใช้ตัวอ่านแบบกฎ (fallback) อัตโนมัติ
3. **LINE**: LINE Developers Console → สร้าง Messaging API channel → ออก Channel access token
   → ใส่ `LINE_CHANNEL_ACCESS_TOKEN` และ `LINE_TO` (userId/groupId ของผู้รับ)

## Usage

```bash
python main.py --demo --dry-run   # ทดสอบด้วยอีเมลตัวอย่าง (sample_emails.json) ไม่ส่งเข้า LINE
python main.py --dry-run          # อ่าน Gmail จริง แสดงสรุปอย่างเดียว
python main.py                    # อ่าน Gmail จริง แล้วส่ง LINE
python main.py --query 'subject:"Interview Appointment" newer_than:7d'
```
