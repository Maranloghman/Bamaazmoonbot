import os
import re
import json
import html
import asyncio
import requests
import pdfplumber
import google.generativeai as genai
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")

genai.configure(api_key=GEMINI_KEY)
# اگر مدل خاصی خطا داد، می‌توانی در Secrets متغیر GEMINI_MODEL را تنظیم کنی
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")
model = genai.GenerativeModel(MODEL_NAME)

BASE = "http://www.chap.sch.ir"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
}
os.makedirs("cache", exist_ok=True)

GRADE_NAMES = {
    1: "اول دبستان", 2: "دوم دبستان", 3: "سوم دبستان", 4: "چهارم دبستان",
    5: "پنجم دبستان", 6: "ششم دبستان", 7: "هفتم", 8: "هشتم",
    9: "نهم", 10: "دهم", 11: "یازدهم", 12: "دوازدهم"
}

GRADE_KEYWORDS = {
    1: ["اول دبستان", "پایه اول", "اول ابتدایی", "(اول)"],
    2: ["دوم دبستان", "پایه دوم", "دوم ابتدایی", "(دوم)"],
    3: ["سوم دبستان", "پایه سوم", "سوم ابتدایی", "(سوم)"],
    4: ["چهارم دبستان", "پایه چهارم", "چهارم ابتدایی", "(چهارم)"],
    5: ["پنجم دبستان", "پایه پنجم", "پنجم ابتدایی", "(پنجم)"],
    6: ["ششم دبستان", "پایه ششم", "ششم ابتدایی", "(ششم)"],
    7: ["هفتم", "پایه هفتم"],
    8: ["هشتم", "پایه هشتم"],
    9: ["نهم", "پایه نهم"],
    10: ["دهم", "پایه دهم"],
    11: ["یازدهم", "پایه یازدهم"],
    12: ["دوازدهم", "پایه دوازدهم"],
}

CATALOG = None
PDF_CACHE = {}
CHAPTER_CACHE = {}

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r

def get_catalog():
    global CATALOG
    if CATALOG is not None:
        return CATALOG
    books = []
    seen = set()
    for page in range(0, 10):
        url = f"{BASE}/books" if page == 0 else f"{BASE}/books?page={page}"
        try:
            r = fetch(url)
        except Exception:
            break
        soup = BeautifulSoup(r.text, "html.parser")
        found = 0
        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = re.search(r"/books/(\d+)", href)
            if not m:
                continue
            bid = m.group(1)
            if bid in seen:
                continue
            title = a.get_text(" ", strip=True)
            if len(title) < 2:
                continue
            card = a.find_parent(["div", "article", "li", "tr"]) or a.parent
            text = card.get_text(" ", strip=True) if card else title
            seen.add(bid)
            books.append({"id": bid, "title": title[:80], "text": text})
            found += 1
        if found == 0:
            break
    CATALOG = books
    return CATALOG

def filter_books(grade):
    books = get_catalog()
    kws = GRADE_KEYWORDS.get(grade, [])
    out = []
    for b in books:
        t = b["text"]
        if any(k in t for k in kws):
            out.append(b)
    return out[:20]

def get_pdf_url(book_id):
    url = f"{BASE}/books/{book_id}"
    r = fetch(url)
    soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.find_all("a", href=True):
        h = a["href"].lower()
        if ".pdf" in h or "lbooks" in h:
            return urljoin(url, a["href"])
    for tag in soup.select("iframe[src], object[data], embed[src]"):
        src = tag.get("src") or tag.get("data")
        if src and (".pdf" in src.lower() or "lbooks" in src.lower()):
            return urljoin(url, src)
    return None

def download_pdf(book_id):
    if book_id in PDF_CACHE and os.path.exists(PDF_CACHE[book_id]):
        return PDF_CACHE[book_id]
    pdf_url = get_pdf_url(book_id)
    if not pdf_url:
        raise Exception("لینک PDF برای این کتاب پیدا نشد")
    path = f"cache/{book_id}.pdf"
    r = requests.get(
        pdf_url,
        headers={**HEADERS, "Referer": f"{BASE}/books/{book_id}"},
        timeout=180
    )
    r.raise_for_status()
    with open(path, "wb") as f:
        f.write(r.content)
    PDF_CACHE[book_id] = path
    return path

def extract_chapters(pdf_path):
    if pdf_path in CHAPTER_CACHE:
        return CHAPTER_CACHE[pdf_path]
    with pdfplumber.open(pdf_path) as pdf:
        full_text = ""
        for p in pdf.pages:
            full_text += (p.extract_text() or "") + "\n"
    # پیدا کردن سرتیتر فصل‌ها یا درس‌ها
    pattern = re.compile(
        r"(?m)^\s*((?:فصل|درس|بخش)\s*"
        r"(?:[0-9۰-۹]+|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم|یازدهم|دوازدهم)"
        r"[^\n]{0,55})"
    )
    matches = list(pattern.finditer(full_text))
    chapters = []
    if len(matches) >= 2:
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(full_text)
            title = m.group(1).strip()
            text = full_text[m.end():end].strip()
            if len(text) > 200:
                chapters.append({"title": title[:60], "text": text})
    if not chapters:
        # اگر سرتیتر پیدا نشد، کتاب را به چند بخش مساوی تقسیم کن
        chunk_size = max(len(full_text) // 5, 5000)
        for i in range(5):
            part = full_text[i * chunk_size:(i + 1) * chunk_size]
            if len(part) > 200:
                chapters.append({"title": f"بخش {i+1}", "text": part})
    CHAPTER_CACHE[pdf_path] = chapters[:20]
    return CHAPTER_CACHE[pdf_path]

def generate_questions(grade, book_title, chapter_title, chapter_text, n):
    snippet = chapter_text[:12000]
    prompt = f"""تو یک معلم پایه {GRADE_NAMES.get(grade, str(grade))} هستی.
از کتاب «{book_title}» و فصل «{chapter_title}»، دقیقاً {n} سوال چهارگزینه‌ای بساز.

قواعد:
- سطح سوال مناسب دانش‌آموز پایه {grade} باشد.
- ۴ گزینه بده و فقط یک گزینه درست باشد.
- خروجی فقط JSON معتبر باشد، بدون ``` و بدون توضیح اضافه:
[{{"q":"متن سوال","options":["گزینه ۱","گزینه ۲","گزینه ۳","گزینه ۴"],"answer":0,"explain":"توضیح کوتاه"}}]

متن فصل:
{snippet}
"""
    resp = model.generate_content(prompt)
    raw = resp.text.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    m = re.search(r"\[.*\]", raw, re.S)
    if m:
        raw = m.group(0)
    data = json.loads(raw)
    valid = []
    for q in data:
        if (
            isinstance(q.get("q"), str)
            and isinstance(q.get("options"), list)
            and len(q["options"]) == 4
            and isinstance(q.get("answer"), int)
            and 0 <= q["answer"] < 4
        ):
            valid.append(q)
    return valid[:n]

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = []
    row = []
    for g in range(1, 13):
        row.append(InlineKeyboardButton(str(g), callback_data=f"g:{g}"))
        if len(row) == 4:
            kb.append(row)
            row = []
    if row:
        kb.append(row)
    await update.message.reply_text(
        "سلام 👋\nپایه تحصیلی را انتخاب کن تا کتاب‌های همان پایه را بیاورم:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_grade(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    grade = int(q.data.split(":")[1])
    await q.edit_message_text(f"در حال پیدا کردن کتاب‌های {GRADE_NAMES[grade]}...")
    try:
        books = await asyncio.to_thread(filter_books, grade)
    except Exception as e:
        await q.edit_message_text(f"خطا در دریافت فهرست: {e}")
        return
    if not books:
        await q.edit_message_text("کتابی برای این پایه پیدا نشد.")
        return
    kb = [
        [InlineKeyboardButton(b["title"], callback_data=f"b:{b['id']}:{grade}")]
        for b in books
    ]
    await q.edit_message_text(
        f"کتاب موردنظر ({GRADE_NAMES[grade]}) را انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_book(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, bid, grade = q.data.split(":")
    grade = int(grade)
    await q.edit_message_text("در حال دانلود و باز کردن فصل‌ها... ⏳")
    try:
        path = await asyncio.to_thread(download_pdf, bid)
        chs = await asyncio.to_thread(extract_chapters, path)
    except Exception as e:
        await q.edit_message_text(f"خطا در PDF: {e}")
        return
    kb = [
        [InlineKeyboardButton(ch["title"], callback_data=f"c:{bid}:{i}:{grade}")]
        for i, ch in enumerate(chs)
    ]
    await q.edit_message_text(
        "فصل یا درس را انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_chapter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, bid, idx, grade = q.data.split(":")
    kb = [[
        InlineKeyboardButton("۵ سوال", callback_data=f"q:{bid}:{idx}:{grade}:5"),
        InlineKeyboardButton("۱۰ سوال", callback_data=f"q:{bid}:{idx}:{grade}:10"),
        InlineKeyboardButton("۱۵ سوال", callback_data=f"q:{bid}:{idx}:{grade}:15"),
    ]]
    await q.edit_message_text(
        "چند سوال می‌خواهی؟",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_count(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, bid, idx, grade, n = q.data.split(":")
    idx, grade, n = int(idx), int(grade), int(n)
    await q.edit_message_text("در حال ساخت سوال با هوش مصنوعی... ⏳")
    try:
        path = await asyncio.to_thread(download_pdf, bid)
        chs = await asyncio.to_thread(extract_chapters, path)
        ch = chs[idx]
        qs = await asyncio.to_thread(
            generate_questions, grade, "کتاب درسی", ch["title"], ch["text"], n
        )
    except Exception as e:
        await q.edit_message_text(f"خطا در تولید سوال: {e}")
        return
    if not qs:
        await q.edit_message_text("سوالی تولید نشد. دوباره امتحان کن.")
        return
    await q.edit_message_text(f"✅ {len(qs)} سوال ساخته شد برای «{ch['title']}»")
    for i, item in enumerate(qs, 1):
        opts = "\n".join(
            f"{j+1}) {html.escape(str(o))}" for j, o in enumerate(item["options"])
        )
        ans_txt = f"{item['answer']+1}) {item['options'][item['answer']]}"
        explain = html.escape(item.get("explain", ""))
        msg = (
            f"❓ <b>سوال {i}</b>\n{html.escape(item['q'])}\n\n{opts}\n\n"
            f"✅ جواب: <tg-spoiler>{html.escape(ans_txt)}\n💡 {explain}</tg-spoiler>"
        )
        await update.effective_chat.send_message(msg, parse_mode="HTML")

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(on_grade, pattern=r"^g:"))
    app.add_handler(CallbackQueryHandler(on_book, pattern=r"^b:"))
    app.add_handler(CallbackQueryHandler(on_chapter, pattern=r"^c:"))
    app.add_handler(CallbackQueryHandler(on_count, pattern=r"^q:"))
    app.run_polling()

if __name__ == "__main__":
    main()
