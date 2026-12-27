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
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
model = genai.GenerativeModel(MODEL_NAME)

BASE = "http://www.chap.sch.ir"
PRIMARY_URL = f"{BASE}/category/دوره/دوره-آموزش-ابتدایی"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
}
os.makedirs("cache", exist_ok=True)

GRADE_NAMES = {
    4: "پایه چهارم دبستان",
    5: "پایه پنجم دبستان",
    6: "پایه ششم دبستان",
}

GRADE_KEYWORDS = {
    4: ["چهارم", "(چهارم)", "پایه چهارم"],
    5: ["پنجم", "(پنجم)", "پایه پنجم"],
    6: ["ششم", "(ششم)", "پایه ششم"],
}

SUBJECTS = {
    "math": {"label": "ریاضی", "keywords": ["ریاضی"]},
    "farsi": {"label": "فارسی", "keywords": ["فارسی"]},
    "science": {"label": "علوم", "keywords": ["علوم"]},
    "social": {"label": "تعلیمات اجتماعی", "keywords": ["مطالعات اجتماعی", "تعلیمات اجتماعی", "اجتماعی"]},
}

CATALOG = None
BOOK_ID_CACHE = {}
BOOK_TITLE_CACHE = {}
PDF_CACHE = {}
CHAPTER_CACHE = {}

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r

def get_primary_catalog():
    """گرفتن فهرست کل کتاب‌های دوره ابتدایی"""
    global CATALOG
    if CATALOG is not None:
        return CATALOG
    books = []
    seen = set()
    for page in range(0, 4):
        url = PRIMARY_URL if page == 0 else f"{PRIMARY_URL}?page={page}"
        try:
            r = fetch(url)
        except Exception as e:
            print("خطا در دریافت صفحه دوره ابتدایی:", e)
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
            card = a.find_parent(["div", "article", "li", "tr", "td"]) or a.parent
            card_text = card.get_text(" ", strip=True) if card else title
            seen.add(bid)
            books.append({"id": bid, "title": title[:90], "text": (title + " " + card_text)[:300]})
            found += 1
        if found == 0:
            break
    CATALOG = books
    print(f"تعداد کل کتاب‌های ابتدایی پیدا شده: {len(CATALOG)}")
    return CATALOG

def find_book_id(grade, subject_key):
    """پیدا کردن شناسه کتاب بر اساس پایه و درس"""
    cache_key = (grade, subject_key)
    if cache_key in BOOK_ID_CACHE:
        return BOOK_ID_CACHE[cache_key]

    books = get_primary_catalog()
    grade_kws = GRADE_KEYWORDS.get(grade, [])
    subj_kws = SUBJECTS[subject_key]["keywords"]

    candidates = []
    for b in books:
        full = (b["title"] + " " + b["text"]).strip()
        # فیلتر پایه
        if not any(gk in full for gk in grade_kws):
            continue
        # فیلتر درس
        if not any(sk in full for sk in subj_kws):
            continue
        # برای فارسی، کتاب نگارش را جدا کن
        if subject_key == "farsi" and "نگارش" in full:
            continue
        candidates.append(b)

    if not candidates:
        return None

    # انتخاب بهترین گزینه (ترجیح عنوان کوتاه‌تر و دقیق‌تر)
    candidates.sort(key=lambda x: len(x["title"]))
    chosen = candidates[0]
    BOOK_ID_CACHE[cache_key] = chosen["id"]
    BOOK_TITLE_CACHE[chosen["id"]] = f"{SUBJECTS[subject_key]['label']} {GRADE_NAMES[grade]}"
    return chosen["id"]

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
        r"[^\n]{0,50})"
    )
    matches = list(pattern.finditer(full_text))
    chapters = []

    if len(matches) >= 2:
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(full_text)
            title = re.sub(r"\s+", " ", m.group(1)).strip()
            text = full_text[m.end():end].strip()
            if len(text) > 200:
                chapters.append({"title": title[:55], "text": text})

    if not chapters:
        # اگر سرتیتر پیدا نشد، کتاب را به چند بخش مساوی تقسیم کن
        chunk_size = max(len(full_text) // 5, 5000)
        for i in range(5):
            part = full_text[i * chunk_size:(i + 1) * chunk_size]
            if len(part) > 200:
                chapters.append({"title": f"بخش {i+1}", "text": part})

    CHAPTER_CACHE[pdf_path] = chapters[:25]
    return CHAPTER_CACHE[pdf_path]

def generate_questions(grade, book_title, chapter_title, chapter_text, n):
    snippet = chapter_text[:12000]
    prompt = f"""تو یک معلم {GRADE_NAMES.get(grade, str(grade))} هستی.
از کتاب «{book_title}» و فصل/درس «{chapter_title}»، دقیقاً {n} سوال چهارگزینه‌ای بساز.

قواعد:
- سطح سوال مناسب دانش‌آموز {GRADE_NAMES.get(grade, str(grade))} باشد.
- ۴ گزینه بده و فقط یک گزینه درست باشد.
- خروجی فقط JSON معتبر باشد، بدون ``` و بدون توضیح اضافه:
[{{"q":"متن سوال","options":["گزینه ۱","گزینه ۲","گزینه ۳","گزینه ۴"],"answer":0,"explain":"توضیح کوتاه"}}]

متن فصل:
{snippet}
"""
    for attempt in range(2):
        try:
            resp = model.generate_content(prompt)
            raw = resp.text.strip()
            break
        except Exception as e:
            err = str(e)
            if "429" in err and attempt == 0:
                # صبر برای پر شدن سهمیه دقیقه‌ای
                import time
                time.sleep(30)
                continue
            raise e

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

# ---------------- handlers ----------------

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = [[InlineKeyboardButton("ورود به ربات طراحی سوال هوشمند", callback_data="enter")]]
    await update.message.reply_text(
        "🌟 به ربات طراحی سوال هوشمند خوش آمدید\n\nبرای شروع روی دکمه زیر بزنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_enter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [[
        InlineKeyboardButton("پایه چهارم دبستان", callback_data="grade:4"),
        InlineKeyboardButton("پایه پنجم دبستان", callback_data="grade:5"),
        InlineKeyboardButton("پایه ششم دبستان", callback_data="grade:6"),
    ]]
    await q.edit_message_text(
        "لطفاً پایه تحصیلی خود را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_grade(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    grade = int(q.data.split(":")[1])
    kb = [
        [InlineKeyboardButton("ریاضی", callback_data=f"subj:math:{grade}")],
        [InlineKeyboardButton("فارسی", callback_data=f"subj:farsi:{grade}")],
        [InlineKeyboardButton("علوم", callback_data=f"subj:science:{grade}")],
        [InlineKeyboardButton("تعلیمات اجتماعی", callback_data=f"subj:social:{grade}")],
    ]
    await q.edit_message_text(
        f"پایه {GRADE_NAMES[grade]} انتخاب شد.\nلطفاً درس مورد نظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_subject(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str = q.data.split(":")
    grade = int(grade_str)
    subj_label = SUBJECTS[subj_key]["label"]

    await q.edit_message_text(f"در حال پیدا کردن کتاب {subj_label} {GRADE_NAMES[grade]}... ⏳")

    try:
        book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
        if not book_id:
            await q.edit_message_text(f"کتاب {subj_label} برای {GRADE_NAMES[grade]} پیدا نشد.")
            return
        path = await asyncio.to_thread(download_pdf, book_id)
        chapters = await asyncio.to_thread(extract_chapters, path)
    except Exception as e:
        await q.edit_message_text(f"خطا در دریافت کتاب: {e}")
        return

    if not chapters:
        await q.edit_message_text("فصلی برای این کتاب استخراج نشد.")
        return

    kb = [
        [InlineKeyboardButton(ch["title"], callback_data=f"ch:{subj_key}:{grade}:{i}")]
        for i, ch in enumerate(chapters)
    ]
    await q.edit_message_text(
        f"کتاب {subj_label} {GRADE_NAMES[grade]}\nفصل یا درس مورد نظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_chapter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str, idx_str = q.data.split(":")
    grade = int(grade_str)
    idx = int(idx_str)

    kb = [[
        InlineKeyboardButton("۵ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:5"),
        InlineKeyboardButton("۱۰ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:10"),
        InlineKeyboardButton("۱۵ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:15"),
    ]]
    await q.edit_message_text(
        "چند سوال می‌خواهید؟",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_count(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str, idx_str, n_str = q.data.split(":")
    grade = int(grade_str)
    idx = int(idx_str)
    n = int(n_str)

    await q.edit_message_text("در حال طراحی سوال با هوش مصنوعی... ⏳")

    try:
        book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
        path = await asyncio.to_thread(download_pdf, book_id)
        chapters = await asyncio.to_thread(extract_chapters, path)
        ch = chapters[idx]
        book_title = BOOK_TITLE_CACHE.get(book_id, SUBJECTS[subj_key]["label"])
        qs = await asyncio.to_thread(
            generate_questions, grade, book_title, ch["title"], ch["text"], n
        )
    except Exception as e:
        if "429" in str(e):
            await q.edit_message_text(
                "⏳ سهمیه رایگان هوش مصنوعی پر شده است. لطفاً حدود ۳۰ ثانیه صبر کنید و دوباره تلاش کنید."
            )
        else:
            await q.edit_message_text(f"خطا در تولید سوال: {e}")
        return

    if not qs:
        await q.edit_message_text("سوالی تولید نشد. دوباره تلاش کنید.")
        return

    await q.edit_message_text(f"✅ {len(qs)} سوال طراحی شد برای «{ch['title']}»")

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
    app.add_handler(CallbackQueryHandler(on_enter, pattern=r"^enter$"))
    app.add_handler(CallbackQueryHandler(on_grade, pattern=r"^grade:"))
    app.add_handler(CallbackQueryHandler(on_subject, pattern=r"^subj:"))
    app.add_handler(CallbackQueryHandler(on_chapter, pattern=r"^ch:"))
    app.add_handler(CallbackQueryHandler(on_count, pattern=r"^q:"))
    app.run_polling()

if __name__ == "__main__":
    main()
