import os
import re
import json
import html
import time
import asyncio
import requests
import fitz  # PyMuPDF
import google.generativeai as genai
import arabic_reshaper
from bidi.algorithm import get_display
from bs4 import BeautifulSoup
from urllib.parse import urljoin, quote
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")

genai.configure(api_key=GEMINI_KEY)
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
model = genai.GenerativeModel(MODEL_NAME)

BASE = "http://www.chap.sch.ir"
PRIMARY_PATH = "/category/دوره/دوره-آموزش-ابتدایی"
PRIMARY_URL = BASE + quote(PRIMARY_PATH)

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
FONTS_REGISTERED = False

FONT_REG = "cache/Vazirmatn-Regular.ttf"
FONT_BOLD = "cache/Vazirmatn-Bold.ttf"

# پالت رنگی طراحی
COLOR_PRIMARY = HexColor("#1E3A8A")      # سرمه‌ای اصلی
COLOR_ACCENT = HexColor("#2563EB")       # آبی روشن‌تر
COLOR_GOLD = HexColor("#D97706")         # طلایی/نارنجی
COLOR_LIGHT_BG = HexColor("#F1F5F9")     # خاکستری خیلی روشن
COLOR_BLUE_BG = HexColor("#EFF6FF")      # آبی خیلی ملایم
COLOR_GREEN_BG = HexColor("#ECFDF5")     # سبز ملایم
COLOR_GREEN = HexColor("#059669")        # سبز اصلی
COLOR_TEXT = HexColor("#1E293B")         # متن اصلی
COLOR_MUTED = HexColor("#64748B")        # متن فرعی
COLOR_BORDER = HexColor("#CBD5E1")       # خطوط و کادرها
COLOR_WHITE = white

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
OPTION_LETTERS = ["الف", "ب", "ج", "د"]

def to_fa_digits(text):
    return str(text).translate(FA_DIGITS)

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r

def ensure_fonts():
    files = {
        FONT_REG: "https://raw.githubusercontent.com/rastikerdar/vazirmatn/master/fonts/ttf/Vazirmatn-Regular.ttf",
        FONT_BOLD: "https://raw.githubusercontent.com/rastikerdar/vazirmatn/master/fonts/ttf/Vazirmatn-Bold.ttf",
    }
    for path, url in files.items():
        if (not os.path.exists(path)) or (os.path.getsize(path) < 10000):
            try:
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                with open(path, "wb") as f:
                    f.write(r.content)
            except Exception as e:
                print("خطا در دانلود فونت:", e)

def register_fonts():
    global FONTS_REGISTERED
    if FONTS_REGISTERED:
        return
    ensure_fonts()
    pdfmetrics.registerFont(TTFont("Vazirmatn-Regular", FONT_REG))
    pdfmetrics.registerFont(TTFont("Vazirmatn-Bold", FONT_BOLD))
    FONTS_REGISTERED = True

def fa(text):
    """تبدیل اعداد به فارسی + شکل‌دهی و چیدمان راست‌به‌چپ"""
    s = to_fa_digits(str(text))
    try:
        return get_display(arabic_reshaper.reshape(s))
    except Exception:
        return s

# ---------------- بخش اسکرپ و هوش مصنوعی ----------------

def get_primary_catalog():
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
    return CATALOG

def find_book_id(grade, subject_key):
    cache_key = (grade, subject_key)
    if cache_key in BOOK_ID_CACHE:
        return BOOK_ID_CACHE[cache_key]

    books = get_primary_catalog()
    grade_kws = GRADE_KEYWORDS.get(grade, [])
    subj_kws = SUBJECTS[subject_key]["keywords"]

    candidates = []
    for b in books:
        full = (b["title"] + " " + b["text"]).strip()
        if not any(gk in full for gk in grade_kws):
            continue
        if not any(sk in full for sk in subj_kws):
            continue
        if subject_key == "farsi" and "نگارش" in full:
            continue
        candidates.append(b)

    if not candidates:
        return None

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

    doc = fitz.open(pdf_path)
    full_text = "\n".join(page.get_text("text") for page in doc)
    doc.close()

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
- متن گزینه‌ها کوتاه و بدون شماره‌گذاری باشد.
- خروجی فقط JSON معتبر باشد، بدون ``` و بدون توضیح اضافه:
[{{"q":"متن سوال","options":["گزینه ۱","گزینه ۲","گزینه ۳","گزینه ۴"],"answer":0,"explain":"توضیح کوتاه"}}]
متن فصل:
{snippet}
"""
    raw = ""
    for attempt in range(2):
        try:
            resp = model.generate_content(prompt)
            raw = resp.text.strip()
            break
        except Exception as e:
            err = str(e)
            if "429" in err and attempt == 0:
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

# ---------------- ابزارهای طراحی PDF ----------------

class DesignedCanvas(canvas.Canvas):
    """کلاس کانواس سفارشی برای افزودن خودکار پاصفحه و شماره صفحه به همه صفحات"""
    def __init__(self, *args, footer_subject="", **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []
        self.footer_subject = footer_subject

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def _draw_footer(self, page_count):
        W, H = A4
        margin = 40
        # خط تزئینی بالا و پایین پاصفحه
        self.setStrokeColor(COLOR_BORDER)
        self.setLineWidth(0.7)
        self.line(margin, 42, W - margin, 42)
        # خط کوتاه رنگی وسط
        self.setStrokeColor(COLOR_PRIMARY)
        self.setLineWidth(2)
        self.line(W / 2 - 35, 42, W / 2 + 35, 42)

        self.setFont("Vazirmatn-Regular", 8.5)
        self.setFillColor(COLOR_MUTED)
        page_txt = fa(f"صفحه {self._pageNumber} از {page_count}")
        self.drawCentredString(W / 2, 28, page_txt)

        if self.footer_subject:
            self.drawRightString(W - margin, 28, fa(self.footer_subject))
        self.drawString(margin, 28, fa("ربات هوشمند طراحی سوال"))

def draw_rounded_box(c, x, y, w, h, r=8, fill_color=None, stroke_color=None, line_width=1, dash=None):
    c.saveState()
    if fill_color is not None:
        c.setFillColor(fill_color)
    if stroke_color is not None:
        c.setStrokeColor(stroke_color)
        c.setLineWidth(line_width)
        if dash:
            c.setDash(dash)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke_color else 0, fill=1 if fill_color else 0)
    c.restoreState()

def wrap_persian(text, font_name, font_size, max_width, c):
    words = str(text).split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if c.stringWidth(fa(test), font_name, font_size) <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def draw_page_header(c, subject_label, grade_label, chapter_title):
    W, H = A4
    margin = 40
    # بنر بالای صفحه
    banner_h = 62
    banner_y = H - margin - banner_h
    draw_rounded_box(c, margin, banner_y, W - 2 * margin, banner_h, r=12, fill_color=COLOR_PRIMARY)
    # نوار طلایی کوچک تزئینی
    draw_rounded_box(c, margin, banner_y, 14, banner_h, r=6, fill_color=COLOR_GOLD)

    c.setFillColor(COLOR_WHITE)
    c.setFont("Vazirmatn-Bold", 15)
    c.drawRightString(W - margin - 18, banner_y + 36, fa(f"دفترچه آزمون {subject_label}"))
    c.setFont("Vazirmatn-Regular", 10.5)
    c.drawRightString(W - margin - 18, banner_y + 16, fa(f"{grade_label}  |  {chapter_title}"))

    # برچسب سمت چپ بنر
    c.setFont("Vazirmatn-Bold", 9.5)
    c.setFillColor(COLOR_GOLD)
    c.drawString(margin + 26, banner_y + 26, fa("طراحی هوشمند"))

    return banner_y - 14

def draw_info_card(c, top_y, school_name="آموزشگاه"):
    W, H = A4
    margin = 40
    card_h = 56
    y_card = top_y - card_h
    draw_rounded_box(c, margin, y_card, W - 2 * margin, card_h, r=8,
                     fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.8)

    c.setFillColor(COLOR_TEXT)
    c.setFont("Vazirmatn-Bold", 10)
    c.drawRightString(W - margin - 14, y_card + 34, fa(f"نام آموزشگاه: {school_name}"))
    c.setFont("Vazirmatn-Regular", 10)
    c.drawString(margin + 14, y_card + 34, fa("نام و نام خانوادگی: .............................."))

    c.setFont("Vazirmatn-Regular", 9.5)
    c.drawRightString(W - margin - 14, y_card + 12, fa("تاریخ آزمون: ....... / ....... / ۱۴۰"))
    c.drawCentredString(W / 2, y_card + 12, fa("کلاس: ................"))
    c.drawString(margin + 14, y_card + 12, fa("نمره: .................."))

    return y_card - 18

def draw_question_block(c, y, idx, q_text, options):
    """رسم یک سوال با کادر شماره و گزینه‌های ۲ ستونه"""
    W, H = A4
    margin = 40
    right_x = W - margin
    left_x = margin
    inner_w = W - 2 * margin

    # محاسبه ارتفاع مورد نیاز سوال
    q_lines = wrap_persian(q_text, "Vazirmatn-Bold", 11, inner_w - 42, c)

    # چک کردن گزینه‌ها در حالت ۲ ستونه
    col_gap = 14
    col_w = (inner_w - col_gap) / 2
    opt_lines_list = []
    max_opt_lines = 0
    for opt in options:
        lines = wrap_persian(str(opt), "Vazirmatn-Regular", 10, col_w - 34, c)
        opt_lines_list.append(lines)
        max_opt_lines = max(max_opt_lines, len(lines))

    two_col_mode = max_opt_lines <= 2
    if two_col_mode:
        row1_lines = max(len(opt_lines_list[0]), len(opt_lines_list[1]))
        row2_lines = max(len(opt_lines_list[2]), len(opt_lines_list[3]))
        opt_area_h = (row1_lines + row2_lines) * 15 + 20
    else:
        opt_area_h = sum(len(l) for l in opt_lines_list) * 15 + len(opt_lines_list) * 6

    q_block_h = len(q_lines) * 18 + 10
    total_h = q_block_h + opt_area_h + 16

    # اگر جا کم بود، برو صفحه بعد
    if y - total_h < 65:
        c.showPage()
        y = H - 55

    # کادر ملایم پشت سوال
    draw_rounded_box(c, left_x, y - total_h, inner_w, total_h, r=8,
                     fill_color=HexColor("#FFFFFF"), stroke_color=COLOR_BORDER, line_width=0.6)

    # شماره سوال در دایره سرمه‌ای (سمت راست)
    circle_r = 11
    cx = right_x - 18
    cy = y - 18
    c.setFillColor(COLOR_PRIMARY)
    c.circle(cx, cy, circle_r, stroke=0, fill=1)
    c.setFillColor(COLOR_WHITE)
    c.setFont("Vazirmatn-Bold", 10.5)
    c.drawCentredString(cx, cy - 3.5, fa(str(idx)))

    # متن سوال
    ty = y - 15
    c.setFillColor(COLOR_TEXT)
    c.setFont("Vazirmatn-Bold", 11)
    for line in q_lines:
        c.drawRightString(right_x - 36, ty, fa(line))
        ty -= 18

    # گزینه‌ها
    ty -= 6
    if two_col_mode:
        # چیدمان ۲×۲ : ردیف اول الف و ب (از راست به چپ)، ردیف دوم ج و د
        for row_idx in range(2):
            row_opts = [row_idx * 2, row_idx * 2 + 1]
            row_max_lines = max(len(opt_lines_list[i]) for i in row_opts)
            row_h = row_max_lines * 15 + 6
            row_y = ty - row_h + 2

            # ستون راست (گزینه اول ردیف) و ستون چپ (گزینه دوم ردیف)
            x_cols = [right_x - 8 - col_w, left_x + 8]
            for col_i, opt_i in enumerate(row_opts):
                bx = x_cols[col_i]
                draw_rounded_box(c, bx, row_y, col_w, row_h - 2, r=6,
                                 fill_color=COLOR_BLUE_BG, stroke_color=HexColor("#DBEAFE"), line_width=0.6)
                # حرف گزینه در کادر کوچک طلایی/آبی
                letter = OPTION_LETTERS[opt_i]
                c.setFillColor(COLOR_ACCENT)
                c.setFont("Vazirmatn-Bold", 9.5)
                c.drawRightString(bx + col_w - 8, row_y + row_h - 15, fa(f"{letter})"))

                # متن گزینه
                c.setFillColor(COLOR_TEXT)
                c.setFont("Vazirmatn-Regular", 10)
                ly = row_y + row_h - 15
                for line in opt_lines_list[opt_i]:
                    c.drawRightString(bx + col_w - 26, ly, fa(line))
                    ly -= 15
            ty -= row_h + 4
    else:
        for opt_i, lines in enumerate(opt_lines_list):
            box_h = len(lines) * 15 + 6
            bx = left_x + 8
            draw_rounded_box(c, bx, ty - box_h, inner_w - 16, box_h - 2, r=6,
                             fill_color=COLOR_BLUE_BG, stroke_color=HexColor("#DBEAFE"), line_width=0.6)
            letter = OPTION_LETTERS[opt_i]
            c.setFillColor(COLOR_ACCENT)
            c.setFont("Vazirmatn-Bold", 9.5)
            c.drawRightString(right_x - 16, ty - 13, fa(f"{letter})"))
            c.setFillColor(COLOR_TEXT)
            c.setFont("Vazirmatn-Regular", 10)
            ly = ty - 13
            for line in lines:
                c.drawRightString(right_x - 36, ly, fa(line))
                ly -= 15
            ty -= box_h + 4

    return y - total_h - 14

def draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name="آموزشگاه"):
    """صفحه پاسخنامه کلیدی و تشریحی"""
    W, H = A4
    margin = 40
    left_x = margin
    right_x = W - margin
    inner_w = W - 2 * margin

    c.showPage()
    y = draw_page_header(c, f"{subject_label} - پاسخنامه", grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)

    # عنوان بخش اول: جدول کلید پاسخ
    c.setFillColor(COLOR_PRIMARY)
    c.setFont("Vazirmatn-Bold", 12)
    c.drawRightString(right_x, y - 12, fa("جدول کلید پاسخ‌ها"))
    y -= 24

    cols = 5
    cell_gap = 6
    cell_w = (inner_w - (cols - 1) * cell_gap) / cols
    cell_h = 26

    for i, q in enumerate(questions):
        col = i % cols
        row = i // cols
        # چیدمان از راست به چپ
        x = right_x - (col + 1) * cell_w - col * cell_gap
        cy = y - row * (cell_h + cell_gap) - cell_h
        draw_rounded_box(c, x, cy, cell_w, cell_h, r=5,
                         fill_color=COLOR_GREEN_BG, stroke_color=HexColor("#A7F3D0"), line_width=0.8)
        ans_letter = OPTION_LETTERS[q["answer"]]
        c.setFillColor(COLOR_MUTED)
        c.setFont("Vazirmatn-Regular", 8.5)
        c.drawRightString(x + cell_w - 6, cy + 8, fa(f"سوال {i+1}"))
        c.setFillColor(COLOR_GREEN)
        c.setFont("Vazirmatn-Bold", 11)
        c.drawCentredString(x + cell_w / 2, cy + 7, fa(ans_letter))

    rows_used = (len(questions) + cols - 1) // cols
    y -= rows_used * (cell_h + cell_gap) + 20

    # عنوان بخش دوم: پاسخنامه تشریحی
    if y < 110:
        c.showPage()
        y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10

    c.setFillColor(COLOR_PRIMARY)
    c.setFont("Vazirmatn-Bold", 12)
    c.drawRightString(right_x, y - 12, fa("پاسخنامه تشریحی"))
    y -= 28

    for i, q in enumerate(questions, 1):
        q_lines = wrap_persian(q["q"], "Vazirmatn-Bold", 10.5, inner_w - 30, c)
        ans_text = q["options"][q["answer"]]
        ans_line = f"گزینه صحیح: {OPTION_LETTERS[q['answer']]}) {ans_text}"
        ans_lines = wrap_persian(ans_line, "Vazirmatn-Bold", 10, inner_w - 30, c)
        explain = q.get("explain", "")
        exp_lines = wrap_persian(explain, "Vazirmatn-Regular", 9.5, inner_w - 30, c) if explain else []

        card_h = len(q_lines) * 16 + len(ans_lines) * 16 + len(exp_lines) * 14 + 34
        if y - card_h < 65:
            c.showPage()
            y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10

        draw_rounded_box(c, left_x, y - card_h, inner_w, card_h, r=8,
                         fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.7)

        # شماره سوال کوچک
        c.setFillColor(COLOR_PRIMARY)
        c.setFont("Vazirmatn-Bold", 10)
        c.drawRightString(right_x - 12, y - 18, fa(f"سوال {i}:"))

        ty = y - 18
        for line in q_lines:
            c.setFillColor(COLOR_TEXT)
            c.setFont("Vazirmatn-Bold", 10.5)
            c.drawRightString(right_x - 12, ty, fa(line))
            ty -= 16

        # خط جداکننده کوچک
        c.setStrokeColor(COLOR_BORDER)
        c.setLineWidth(0.5)
        c.line(left_x + 12, ty + 4, right_x - 12, ty + 4)
        ty -= 8

        # پاسخ صحیح در نوار سبز
        ans_box_h = len(ans_lines) * 16 + 6
        draw_rounded_box(c, left_x + 10, ty - ans_box_h + 2, inner_w - 20, ans_box_h, r=5,
                         fill_color=COLOR_GREEN_BG, stroke_color=HexColor("#A7F3D0"), line_width=0.6)
        c.setFillColor(COLOR_GREEN)
        c.setFont("Vazirmatn-Bold", 10)
        ly = ty - 10
        for line in ans_lines:
            c.drawRightString(right_x - 18, ly, fa(line))
            ly -= 16
        ty -= ans_box_h + 6

        if exp_lines:
            c.setFillColor(COLOR_MUTED)
            c.setFont("Vazirmatn-Regular", 9.5)
            ly = ty
            for line in exp_lines:
                c.drawRightString(right_x - 18, ly, fa(f"توضیح: {line}" if line == exp_lines[0] else line))
                ly -= 14
            ty = ly

        y -= card_h + 12

def create_quiz_pdf(out_path, grade_label, subject_label, chapter_title, questions, school_name="آموزشگاه"):
    register_fonts()
    footer_txt = f"{subject_label} | {grade_label} | {chapter_title}"
    c = DesignedCanvas(out_path, pagesize=A4, footer_subject=footer_txt)

    W, H = A4
    y = H - 40
    y = draw_page_header(c, subject_label, grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)

    # راهنمای کوتاه
    c.setFillColor(COLOR_MUTED)
    c.setFont("Vazirmatn-Regular", 9)
    c.drawRightString(W - 40, y - 6, fa("توجه: گزینه صحیح هر سوال را با دقت انتخاب کنید. پاسخنامه در انتهای دفترچه آمده است."))
    y -= 24

    for i, q in enumerate(questions, 1):
        y = draw_question_block(c, y, i, q["q"], q["options"])

    # ساخت صفحه پاسخنامه
    draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name)

    c.save()
    return out_path

# ---------------- هندلرهای تلگرام ----------------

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
        f"{GRADE_NAMES[grade]} انتخاب شد.\nلطفاً درس مورد نظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_subject(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str = q.data.split(":")
    grade = int(grade_str)
    subj_label = SUBJECTS[subj_key]["label"]

    await q.edit_message_text(f"در حال آماده‌سازی کتاب {subj_label} {GRADE_NAMES[grade]}... ⏳")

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

    await q.edit_message_text("در حال طراحی سوال و صفحه‌آرایی دفترچه PDF... ⏳")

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

    await q.edit_message_text("در حال صفحه‌آرایی حرفه‌ای و ساخت فایل PDF... ⏳")

    try:
        pdf_out = f"cache/quiz_{update.effective_chat.id}.pdf"
        await asyncio.to_thread(
            create_quiz_pdf,
            pdf_out,
            GRADE_NAMES[grade],
            SUBJECTS[subj_key]["label"],
            ch["title"],
            qs,
            "آموزشگاه"
        )
    except Exception as e:
        await q.edit_message_text(f"خطا در ساخت PDF: {e}")
        return

    await q.edit_message_text(f"✅ {len(qs)} سوال طراحی شد و دفترچه PDF آماده ارسال است.")

    with open(pdf_out, "rb") as f:
        await update.effective_chat.send_document(
            document=f,
            filename=f"quiz_{GRADE_NAMES[grade]}_{SUBJECTS[subj_key]['label']}.pdf",
            caption=(
                f"📚 {SUBJECTS[subj_key]['label']} - {GRADE_NAMES[grade]}\n"
                f"📖 {ch['title']}\n"
                f"❓ تعداد سوال: {len(qs)}\n"
                f"🎨 دارای پاسخنامه کلیدی و تشریحی"
            )
        )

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
