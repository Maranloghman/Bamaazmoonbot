import os
import re
import json
import gzip
import html
import time
import asyncio
import requests
import fitz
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
ADMIN_ID = os.environ.get("ADMIN_ID", "").strip()
GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
GH_REPO = os.environ.get("GH_REPO", "Maranloghman/Bamaazmoonbot").strip()

genai.configure(api_key=GEMINI_KEY)
MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.8-flash"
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
BOOKS_INDEX = None
CHAPTERS_PRECOMPUTED = None
BOOK_ID_CACHE = {}
BOOK_TITLE_CACHE = {}
PDF_CACHE = {}
CHAPTER_CACHE = {}
FONTS_REGISTERED = False

# تنظیمات قابل تغییر توسط ادمین در طول اجرا
RUNTIME_SETTINGS = {
    "school_name": "آموزشگاه",
}

FONT_REG = "cache/Vazirmatn-Regular.ttf"
FONT_BOLD = "cache/Vazirmatn-Bold.ttf"

COLOR_PRIMARY = HexColor("#1E3A8A")
COLOR_ACCENT = HexColor("#2563EB")
COLOR_GOLD = HexColor("#D97706")
COLOR_GOLD_LIGHT = HexColor("#FEF3C7")
COLOR_LIGHT_BG = HexColor("#F8FAFC")
COLOR_BLUE_BG = HexColor("#EFF6FF")
COLOR_BLUE_BORDER = HexColor("#BFDBFE")
COLOR_GREEN_BG = HexColor("#ECFDF5")
COLOR_GREEN_BORDER = HexColor("#A7F3D0")
COLOR_GREEN = HexColor("#059669")
COLOR_TEXT = HexColor("#1E293B")
COLOR_MUTED = HexColor("#64748B")
COLOR_BORDER = HexColor("#CBD5E1")
COLOR_SHADOW = HexColor("#E2E8F0")
COLOR_WHITE = white

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
OPTION_LETTERS = ["الف", "ب", "ج", "د"]

def is_admin(user_id: int) -> bool:
    return bool(ADMIN_ID) and str(user_id) == str(ADMIN_ID)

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
    s = to_fa_digits(str(text))
    try:
        return get_display(arabic_reshaper.reshape(s))
    except Exception:
        return s

# ---------------- کش ----------------

def load_books_index():
    global BOOKS_INDEX
    if BOOKS_INDEX is not None:
        return BOOKS_INDEX
    path = "data/books.json"
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                BOOKS_INDEX = json.load(f)
                return BOOKS_INDEX
        except Exception:
            pass
    BOOKS_INDEX = {}
    return BOOKS_INDEX

def load_precomputed_chapters():
    global CHAPTERS_PRECOMPUTED
    if CHAPTERS_PRECOMPUTED is not None:
        return CHAPTERS_PRECOMPUTED
    path = "data/chapters.json.gz"
    if os.path.exists(path):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                CHAPTERS_PRECOMPUTED = json.load(f)
                return CHAPTERS_PRECOMPUTED
        except Exception:
            pass
    CHAPTERS_PRECOMPUTED = {}
    return CHAPTERS_PRECOMPUTED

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
        except Exception:
            break
        soup = BeautifulSoup(r.text, "html.parser")
        found = 0
        for a in soup.find_all("a", href=True):
            m = re.search(r"/books/(\d+)", a["href"])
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

    index = load_books_index()
    key = f"{grade}:{subject_key}"
    if key in index:
        bid = index[key]["id"]
        BOOK_ID_CACHE[cache_key] = bid
        BOOK_TITLE_CACHE[bid] = index[key].get("title") or f"{SUBJECTS[subject_key]['label']} {GRADE_NAMES[grade]}"
        return bid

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
    path = f"cache/{book_id}.pdf"
    if os.path.exists(path) and os.path.getsize(path) > 100000:
        PDF_CACHE[book_id] = path
        return path
    pdf_url = get_pdf_url(book_id)
    if not pdf_url:
        raise Exception("لینک PDF پیدا نشد")
    r = requests.get(pdf_url, headers={**HEADERS, "Referer": f"{BASE}/books/{book_id}"}, timeout=180)
    r.raise_for_status()
    with open(path, "wb") as f:
        f.write(r.content)
    PDF_CACHE[book_id] = path
    return path

def extract_chapters_from_pdf(pdf_path):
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

def get_chapters_for_book(book_id):
    pre = load_precomputed_chapters()
    if str(book_id) in pre:
        return pre[str(book_id)]
    if book_id in pre:
        return pre[book_id]
    local_json = f"cache/{book_id}.json"
    if os.path.exists(local_json):
        try:
            with open(local_json, "r", encoding="utf-8") as f:
                data = json.load(f)
                CHAPTER_CACHE[book_id] = data
                return data
        except Exception:
            pass
    pdf_path = download_pdf(book_id)
    chapters = extract_chapters_from_pdf(pdf_path)
    try:
        with open(local_json, "w", encoding="utf-8") as f:
            json.dump(chapters, f, ensure_ascii=False)
    except Exception:
        pass
    CHAPTER_CACHE[book_id] = chapters
    return chapters

def generate_questions(grade, book_title, chapter_title, chapter_text, n):
    snippet = chapter_text[:12000]
    prompt = f"""تو یک معلم {GRADE_NAMES.get(grade, str(grade))} هستی.
از کتاب «{book_title}» و فصل/درس «{chapter_title}»، دقیقاً {n} سوال چهارگزینه‌ای بساز.
قواعد:
- سطح سوال مناسب دانش‌آموز {GRADE_NAMES.get(grade, str(grade))} باشد.
- دقیقاً ۴ گزینه بده، همه گزینه‌ها متن واقعی و غیرخالی داشته باشند.
- گزینه‌ها کوتاه و بدون شماره‌گذاری باشند.
- فقط یک گزینه درست باشد.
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
        opts = q.get("options")
        if (
            isinstance(q.get("q"), str) and q["q"].strip()
            and isinstance(opts, list) and len(opts) == 4
            and all(isinstance(o, str) and o.strip() for o in opts)
            and isinstance(q.get("answer"), int)
            and 0 <= q["answer"] < 4
        ):
            cleaned = [re.sub(r"^\s*(?:[الفبجد۱-۴1-4]\s*[\)\-\.])\s*", "", o.strip()) for o in opts]
            q["options"] = cleaned
            if not q.get("explain"):
                q["explain"] = ""
            valid.append(q)
    return valid[:n]

# ---------------- PDF ----------------

class DesignedCanvas(canvas.Canvas):
    def __init__(self, *args, footer_subject="", **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []
        self.footer_subject = footer_subject

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        self._saved_page_states.append(dict(self.__dict__))
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def _draw_footer(self, page_count):
        W, H = A4
        margin = 40
        self.setStrokeColor(COLOR_BORDER)
        self.setLineWidth(0.7)
        self.line(margin, 44, W - margin, 44)
        self.setStrokeColor(COLOR_GOLD)
        self.setLineWidth(1.8)
        self.line(W / 2 - 30, 44, W / 2 + 30, 44)
        self.setFont("Vazirmatn-Bold", 8.5)
        self.setFillColor(COLOR_PRIMARY)
        self.drawCentredString(W / 2, 29, fa(f"صفحه {self._pageNumber} از {page_count}"))
        self.setFont("Vazirmatn-Regular", 8)
        self.setFillColor(COLOR_MUTED)
        if self.footer_subject:
            self.drawRightString(W - margin, 29, fa(self.footer_subject))
        self.drawString(margin, 29, fa("ربات هوشمند طراحی سوال"))

def draw_rounded_box(c, x, y, w, h, r=8, fill_color=None, stroke_color=None, line_width=1):
    c.saveState()
    if fill_color is not None:
        c.setFillColor(fill_color)
    if stroke_color is not None:
        c.setStrokeColor(stroke_color)
        c.setLineWidth(line_width)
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
    banner_h = 68
    banner_y = H - 32 - banner_h
    draw_rounded_box(c, margin + 2, banner_y - 3, W - 2 * margin, banner_h, r=14, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, margin, banner_y, W - 2 * margin, banner_h, r=14, fill_color=COLOR_PRIMARY)
    draw_rounded_box(c, W - margin - 16, banner_y, 16, banner_h, r=10, fill_color=COLOR_GOLD)
    draw_rounded_box(c, margin, banner_y, 8, banner_h, r=6, fill_color=COLOR_GOLD)
    c.setFillColor(COLOR_WHITE)
    c.setFont("Vazirmatn-Bold", 15.5)
    c.drawRightString(W - margin - 28, banner_y + 40, fa(f"دفترچه آزمون {subject_label}"))
    c.setFont("Vazirmatn-Regular", 10.5)
    c.setFillColor(HexColor("#DBEAFE"))
    c.drawRightString(W - margin - 28, banner_y + 18, fa(f"{grade_label}  |  {chapter_title}"))
    c.setFont("Vazirmatn-Bold", 9.5)
    c.setFillColor(COLOR_GOLD_LIGHT)
    c.drawString(margin + 18, banner_y + 28, fa("✦ طراحی هوشمند ✦"))
    return banner_y - 14

def draw_info_card(c, top_y, school_name="آموزشگاه"):
    W, H = A4
    margin = 40
    card_h = 58
    y_card = top_y - card_h
    draw_rounded_box(c, margin + 2, y_card - 2, W - 2 * margin, card_h, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, margin, y_card, W - 2 * margin, card_h, r=10,
                     fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.8)
    c.setFillColor(COLOR_PRIMARY)
    c.setFont("Vazirmatn-Bold", 10)
    c.drawRightString(W - margin - 14, y_card + 35, fa(f"نام آموزشگاه: {school_name}"))
    c.setFillColor(COLOR_TEXT)
    c.setFont("Vazirmatn-Regular", 10)
    c.drawString(margin + 14, y_card + 35, fa("نام و نام خانوادگی: .............................."))
    c.setFont("Vazirmatn-Regular", 9.5)
    c.drawRightString(W - margin - 14, y_card + 13, fa("تاریخ آزمون: ....... / ....... / ۱۴۰"))
    c.drawCentredString(W / 2, y_card + 13, fa("کلاس: ................"))
    c.drawString(margin + 14, y_card + 13, fa("نمره: .................."))
    return y_card - 18

def draw_question_block(c, y, idx, q_text, options):
    W, H = A4
    margin = 40
    right_x = W - margin
    left_x = margin
    inner_w = W - 2 * margin
    col_gap = 16
    col_w = (inner_w - col_gap) / 2
    text_max_w = col_w - 42
    q_lines = wrap_persian(q_text, "Vazirmatn-Bold", 10.8, inner_w - 52, c)
    opt_lines_list = [wrap_persian(str(opt), "Vazirmatn-Regular", 10, text_max_w, c) for opt in options]
    max_opt_lines = max(len(l) for l in opt_lines_list)
    two_col_mode = max_opt_lines <= 2
    if two_col_mode:
        row1_h = max(len(opt_lines_list[0]), len(opt_lines_list[1])) * 14 + 12
        row2_h = max(len(opt_lines_list[2]), len(opt_lines_list[3])) * 14 + 12
        opt_area_h = row1_h + row2_h + 6
    else:
        row_hs = [len(l) * 14 + 10 for l in opt_lines_list]
        opt_area_h = sum(row_hs) + 12
    q_block_h = len(q_lines) * 17 + 14
    total_h = q_block_h + opt_area_h + 14
    if y - total_h < 65:
        c.showPage()
        y = H - 55
    draw_rounded_box(c, left_x + 2, y - total_h - 2, inner_w, total_h, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, left_x, y - total_h, inner_w, total_h, r=10,
                     fill_color=COLOR_WHITE, stroke_color=COLOR_BORDER, line_width=0.7)
    cx = right_x - 18
    cy = y - 19
    c.setFillColor(COLOR_PRIMARY)
    c.circle(cx, cy, 11, stroke=0, fill=1)
    c.setFillColor(COLOR_WHITE)
    c.setFont("Vazirmatn-Bold", 10.5)
    c.drawCentredString(cx, cy - 3.5, fa(str(idx)))
    ty = y - 16
    c.setFillColor(COLOR_TEXT)
    c.setFont("Vazirmatn-Bold", 10.8)
    for line in q_lines:
        c.drawRightString(right_x - 38, ty, fa(line))
        ty -= 17
    ty = y - q_block_h - 4
    if two_col_mode:
        bx_r = right_x - 6 - col_w
        bx_l = left_x + 6
        for row_idx, row_opts in enumerate(([0, 1], [2, 3])):
            row_h = max(len(opt_lines_list[row_opts[0]]), len(opt_lines_list[row_opts[1]])) * 14 + 12
            row_y = ty - row_h
            for col_i, opt_i in enumerate(row_opts):
                bx = bx_r if col_i == 0 else bx_l
                draw_rounded_box(c, bx, row_y, col_w, row_h - 2, r=7,
                                 fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
                badge_cx = bx + col_w - 17
                badge_cy = row_y + (row_h - 2) / 2
                c.setFillColor(COLOR_ACCENT)
                c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
                c.setFillColor(COLOR_WHITE)
                c.setFont("Vazirmatn-Bold", 9.5)
                c.drawCentredString(badge_cx, badge_cy - 3.2, fa(OPTION_LETTERS[opt_i]))
                c.setFillColor(COLOR_TEXT)
                c.setFont("Vazirmatn-Regular", 10)
                lines = opt_lines_list[opt_i]
                ly = row_y + (row_h - 2) / 2 + (len(lines) - 1) * 7 - 3
                for line in lines:
                    c.drawRightString(bx + col_w - 32, ly, fa(line))
                    ly -= 14
            ty -= row_h + 6
    else:
        for opt_i, lines in enumerate(opt_lines_list):
            box_h = len(lines) * 14 + 12
            bx = left_x + 6
            bw = inner_w - 12
            box_y = ty - box_h
            draw_rounded_box(c, bx, box_y, bw, box_h - 2, r=7,
                             fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
            badge_cx = bx + bw - 17
            badge_cy = box_y + (box_h - 2) / 2
            c.setFillColor(COLOR_ACCENT)
            c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
            c.setFillColor(COLOR_WHITE)
            c.setFont("Vazirmatn-Bold", 9.5)
            c.drawCentredString(badge_cx, badge_cy - 3.2, fa(OPTION_LETTERS[opt_i]))
            c.setFillColor(COLOR_TEXT)
            c.setFont("Vazirmatn-Regular", 10)
            ly = box_y + (box_h - 2) / 2 + (len(lines) - 1) * 7 - 3
            for line in lines:
                c.drawRightString(bx + bw - 32, ly, fa(line))
                ly -= 14
            ty -= box_h + 4
    return y - total_h - 12

def draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name="آموزشگاه"):
    W, H = A4
    margin = 40
    left_x = margin
    right_x = W - margin
    inner_w = W - 2 * margin
    c.showPage()
    y = draw_page_header(c, f"{subject_label} - پاسخنامه", grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)
    c.setFillColor(COLOR_PRIMARY)
    c.setFont("Vazirmatn-Bold", 12.5)
    c.drawRightString(right_x, y - 10, fa("جدول کلید پاسخ‌ها"))
    c.setStrokeColor(COLOR_GOLD)
    c.setLineWidth(1.5)
    c.line(right_x - 120, y - 15, right_x, y - 15)
    y -= 28
    cols = 5
    cell_gap = 8
    cell_w = (inner_w - (cols - 1) * cell_gap) / cols
    cell_h = 28
    for i, q in enumerate(questions):
        col = i % cols
        row = i // cols
        x = right_x - (col + 1) * cell_w - col * cell_gap
        cy = y - row * (cell_h + cell_gap) - cell_h
        draw_rounded_box(c, x, cy, cell_w, cell_h, r=6,
                         fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.8)
        c.setFillColor(COLOR_MUTED)
        c.setFont("Vazirmatn-Regular", 8.5)
        c.drawRightString(x + cell_w - 6, cy + 9, fa(f"سوال {i+1}"))
        c.setFillColor(COLOR_GREEN)
        c.setFont("Vazirmatn-Bold", 11.5)
        c.drawCentredString(x + cell_w / 2, cy + 8, fa(OPTION_LETTERS[q["answer"]]))
    rows_used = (len(questions) + cols - 1) // cols
    y -= rows_used * (cell_h + cell_gap) + 24
    if y < 130:
        c.showPage()
        y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10
    c.setFillColor(COLOR_PRIMARY)
    c.setFont("Vazirmatn-Bold", 12.5)
    c.drawRightString(right_x, y - 10, fa("پاسخنامه تشریحی"))
    c.setStrokeColor(COLOR_GOLD)
    c.setLineWidth(1.5)
    c.line(right_x - 120, y - 15, right_x, y - 15)
    y -= 30
    for i, q in enumerate(questions, 1):
        q_lines = wrap_persian(q["q"], "Vazirmatn-Bold", 10.2, inner_w - 54, c)
        ans_text = q["options"][q["answer"]]
        ans_line = f"گزینه صحیح: {OPTION_LETTERS[q['answer']]}) {ans_text}"
        ans_lines = wrap_persian(ans_line, "Vazirmatn-Bold", 9.8, inner_w - 54, c)
        explain = q.get("explain", "")
        exp_lines = wrap_persian(explain, "Vazirmatn-Regular", 9.2, inner_w - 54, c) if explain else []
        card_h = max(len(q_lines) * 16 + 14, 34) + len(ans_lines) * 15 + 10 + (len(exp_lines) * 14 + 8 if exp_lines else 0) + 16
        if y - card_h < 70:
            c.showPage()
            y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10
        draw_rounded_box(c, left_x + 2, y - card_h - 2, inner_w, card_h, r=10, fill_color=COLOR_SHADOW)
        draw_rounded_box(c, left_x, y - card_h, inner_w, card_h, r=10,
                         fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.7)
        cx = right_x - 16
        cy = y - 17
        c.setFillColor(COLOR_PRIMARY)
        c.circle(cx, cy, 9.5, stroke=0, fill=1)
        c.setFillColor(COLOR_WHITE)
        c.setFont("Vazirmatn-Bold", 9.5)
        c.drawCentredString(cx, cy - 3.2, fa(str(i)))
        ty = y - 14
        c.setFillColor(COLOR_TEXT)
        c.setFont("Vazirmatn-Bold", 10.2)
        for line in q_lines:
            c.drawRightString(right_x - 34, ty, fa(line))
            ty -= 16
        ty -= 4
        ans_box_h = len(ans_lines) * 15 + 6
        draw_rounded_box(c, left_x + 10, ty - ans_box_h, inner_w - 20, ans_box_h, r=6,
                         fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        c.setFillColor(COLOR_GREEN)
        c.setFont("Vazirmatn-Bold", 9.8)
        ly = ty - 11
        for line in ans_lines:
            c.drawRightString(right_x - 18, ly, fa(line))
            ly -= 15
        ty -= ans_box_h + 6
        if exp_lines:
            c.setFillColor(COLOR_MUTED)
            c.setFont("Vazirmatn-Regular", 9.2)
            ly = ty - 2
            for idx_l, line in enumerate(exp_lines):
                prefix = "توضیح: " if idx_l == 0 else "       "
                c.drawRightString(right_x - 18, ly, fa(prefix + line))
                ly -= 14
        y -= card_h + 12

def create_quiz_pdf(out_path, grade_label, subject_label, chapter_title, questions, school_name="آموزشگاه"):
    register_fonts()
    footer_txt = f"{subject_label} | {grade_label} | {chapter_title}"
    c = DesignedCanvas(out_path, pagesize=A4, footer_subject=footer_txt)
    W, H = A4
    y = H - 28
    y = draw_page_header(c, subject_label, grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)
    c.setFillColor(COLOR_MUTED)
    c.setFont("Vazirmatn-Regular", 9)
    c.drawRightString(W - 40, y - 4, fa("توجه: گزینه صحیح هر سوال را با دقت انتخاب کنید. پاسخنامه در انتهای دفترچه آمده است."))
    y -= 22
    for i, q in enumerate(questions, 1):
        y = draw_question_block(c, y, i, q["q"], q["options"])
    draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name)
    c.save()
    return out_path

# ---------------- منو و مدیریت ----------------

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = [[InlineKeyboardButton("ورود به ربات طراحی سوال هوشمند", callback_data="enter")]]
    if is_admin(update.effective_user.id):
        kb.append([InlineKeyboardButton("🛠 پنل مدیریت", callback_data="admin_panel")])
    await update.message.reply_text(
        "🌟 به ربات طراحی سوال هوشمند خوش آمدید\n\nبرای شروع روی دکمه زیر بزنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def show_home(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [[InlineKeyboardButton("ورود به ربات طراحی سوال هوشمند", callback_data="enter")]]
    if is_admin(q.from_user.id):
        kb.append([InlineKeyboardButton("🛠 پنل مدیریت", callback_data="admin_panel")])
    await q.edit_message_text(
        "🌟 به ربات طراحی سوال هوشمند خوش آمدید\n\nبرای شروع روی دکمه زیر بزنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_enter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [
        [
            InlineKeyboardButton("پایه چهارم دبستان", callback_data="grade:4"),
            InlineKeyboardButton("پایه پنجم دبستان", callback_data="grade:5"),
            InlineKeyboardButton("پایه ششم دبستان", callback_data="grade:6"),
        ],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="home")],
    ]
    await q.edit_message_text("لطفاً پایه تحصیلی خود را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_grade(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    grade = int(q.data.split(":")[1])
    kb = [
        [InlineKeyboardButton("ریاضی", callback_data=f"subj:math:{grade}")],
        [InlineKeyboardButton("فارسی", callback_data=f"subj:farsi:{grade}")],
        [InlineKeyboardButton("علوم", callback_data=f"subj:science:{grade}")],
        [InlineKeyboardButton("تعلیمات اجتماعی", callback_data=f"subj:social:{grade}")],
        [InlineKeyboardButton("🔙 بازگشت به پایه‌ها", callback_data="enter")],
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
            kb = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]]
            await q.edit_message_text(f"کتاب پیدا نشد.", reply_markup=InlineKeyboardMarkup(kb))
            return
        chapters = await asyncio.to_thread(get_chapters_for_book, book_id)
    except Exception as e:
        kb = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]]
        await q.edit_message_text(f"خطا: {e}", reply_markup=InlineKeyboardMarkup(kb))
        return
    if not chapters:
        kb = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]]
        await q.edit_message_text("فصلی پیدا نشد.", reply_markup=InlineKeyboardMarkup(kb))
        return
    kb = [[InlineKeyboardButton(ch["title"], callback_data=f"ch:{subj_key}:{grade}:{i}")] for i, ch in enumerate(chapters)]
    kb.append([InlineKeyboardButton("🔙 بازگشت به درس‌ها", callback_data=f"grade:{grade}")])
    await q.edit_message_text(
        f"کتاب {subj_label} {GRADE_NAMES[grade]}\nفصل را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_chapter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str, idx_str = q.data.split(":")
    grade = int(grade_str)
    idx = int(idx_str)
    kb = [
        [
            InlineKeyboardButton("۵ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:5"),
            InlineKeyboardButton("۱۰ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:10"),
            InlineKeyboardButton("۱۵ سوال", callback_data=f"q:{subj_key}:{grade}:{idx}:15"),
        ],
        [InlineKeyboardButton("🔙 بازگشت به فصل‌ها", callback_data=f"subj:{subj_key}:{grade}")],
    ]
    await q.edit_message_text("چند سوال می‌خواهید؟", reply_markup=InlineKeyboardMarkup(kb))

async def on_count(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str, idx_str, n_str = q.data.split(":")
    grade = int(grade_str)
    idx = int(idx_str)
    n = int(n_str)
    await q.edit_message_text("در حال طراحی سوال... ⏳")
    try:
        book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
        chapters = await asyncio.to_thread(get_chapters_for_book, book_id)
        ch = chapters[idx]
        book_title = BOOK_TITLE_CACHE.get(book_id, SUBJECTS[subj_key]["label"])
        qs = await asyncio.to_thread(generate_questions, grade, book_title, ch["title"], ch["text"], n)
    except Exception as e:
        if "429" in str(e):
            await q.edit_message_text("⏳ سهمیه رایگان پر شده. ۳۰ ثانیه صبر کنید و دوباره تلاش کنید.")
        else:
            await q.edit_message_text(f"خطا در تولید سوال: {e}")
        return
    if not qs:
        await q.edit_message_text("سوالی تولید نشد.")
        return
    await q.edit_message_text("در حال ساخت PDF... ⏳")
    try:
        pdf_out = f"cache/quiz_{update.effective_chat.id}.pdf"
        await asyncio.to_thread(
            create_quiz_pdf, pdf_out,
            GRADE_NAMES[grade], SUBJECTS[subj_key]["label"], ch["title"], qs,
            RUNTIME_SETTINGS["school_name"]
        )
    except Exception as e:
        await q.edit_message_text(f"خطا در ساخت PDF: {e}")
        return
    await q.edit_message_text(f"✅ {len(qs)} سوال طراحی شد و PDF آماده است.")
    with open(pdf_out, "rb") as f:
        await update.effective_chat.send_document(
            document=f,
            filename=f"quiz_{GRADE_NAMES[grade]}_{SUBJECTS[subj_key]['label']}.pdf",
            caption=f"📚 {SUBJECTS[subj_key]['label']} - {GRADE_NAMES[grade]}\n📖 {ch['title']}\n❓ {len(qs)} سوال"
        )

# ---------------- پنل ادمین ----------------

async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ این دستور فقط برای مدیر است.")
        return
    kb = [
        [InlineKeyboardButton("📊 وضعیت ربات", callback_data="admin_status")],
        [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")],
        [InlineKeyboardButton("🔄 به‌روزرسانی کش کتاب‌ها", callback_data="admin_cache")],
        [InlineKeyboardButton("📢 راهنمای مدیریت", callback_data="admin_help")],
    ]
    await update.message.reply_text(
        f"🛠 پنل مدیریت\nنام آموزشگاه فعلی: {RUNTIME_SETTINGS['school_name']}",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def admin_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not is_admin(q.from_user.id):
        await q.edit_message_text("⛔ دسترسی ندارید.")
        return
    kb_back = [[InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="admin_panel")]]

    if q.data == "admin_panel":
        kb = [
            [InlineKeyboardButton("📊 وضعیت ربات", callback_data="admin_status")],
            [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")],
            [InlineKeyboardButton("🔄 به‌روزرسانی کش کتاب‌ها", callback_data="admin_cache")],
            [InlineKeyboardButton("📢 راهنمای مدیریت", callback_data="admin_help")],
        ]
        await q.edit_message_text(
            f"🛠 پنل مدیریت\nنام آموزشگاه فعلی: {RUNTIME_SETTINGS['school_name']}",
            reply_markup=InlineKeyboardMarkup(kb)
        )
    elif q.data == "admin_status":
        books = load_books_index()
        chapters = load_precomputed_chapters()
        txt = (
            "📊 وضعیت ربات:\n"
            f"• کش کتاب‌ها: {'موجود ✅' if books else 'موجود نیست ❌'}\n"
            f"• تعداد کتاب در کش: {len(books)}\n"
            f"• کش فصل‌ها: {'موجود ✅' if chapters else 'موجود نیست ❌'}\n"
            f"• تعداد کتاب با فصل: {len(chapters)}\n"
            f"• نام آموزشگاه: {RUNTIME_SETTINGS['school_name']}\n"
            f"• مدل هوش مصنوعی: {MODEL_NAME}"
        )
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_school":
        ctx.user_data["awaiting_school"] = True
        await q.edit_message_text(
            "نام جدید آموزشگاه را بفرستید (مثلاً: دبستان شهید بهشتی).\nبرای لغو /admin را بزنید.",
            reply_markup=InlineKeyboardMarkup(kb_back)
        )
    elif q.data == "admin_cache":
        if not GH_TOKEN:
            await q.edit_message_text(
                "برای فعال شدن این دکمه باید در گیت‌هاب یک Secret به نام GH_TOKEN بسازید "
                "و به آن دسترسی Actions بدهید. در غیر این صورت از تب Actions گیت‌هاب، "
                "ورک‌فلو Build Textbook Cache را دستی اجرا کنید.",
                reply_markup=InlineKeyboardMarkup(kb_back)
            )
            return
        ok, msg = await asyncio.to_thread(trigger_github_cache_workflow)
        await q.edit_message_text(("✅ " if ok else "❌ ") + msg, reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_help":
        txt = (
            "راهنمای مدیر:\n"
            "1) /admin یا دکمه پنل مدیریت\n"
            "2) تغییر نام آموزشگاه: برای PDF فعلی استفاده می‌شود "
            "(تا وقتی ربات روشن است نگه داشته می‌شود).\n"
            "3) به‌روزرسانی کش: نیاز به Secret GH_TOKEN دارد.\n"
            "4) آیدی شما: " + str(q.from_user.id)
        )
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb_back))

def trigger_github_cache_workflow():
    try:
        url = f"https://api.github.com/repos/{GH_REPO}/actions/workflows/build_cache.yml/dispatches"
        headers = {
            "Authorization": f"Bearer {GH_TOKEN}",
            "Accept": "application/vnd.github+json",
        }
        r = requests.post(url, headers=headers, json={"ref": "main"}, timeout=30)
        if r.status_code == 204:
            return True, "درخواست به‌روزرسانی کش به گیت‌هاب ارسال شد. چند دقیقه بعد دوباره امتحان کنید."
        return False, f"خطا ({r.status_code}): {r.text[:200]}"
    except Exception as e:
        return False, f"خطا: {e}"

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.user_data.get("awaiting_school"):
        if not is_admin(update.effective_user.id):
            return
        new_name = update.message.text.strip()[:60]
        if not new_name:
            await update.message.reply_text("نام نامعتبر است.")
            return
        RUNTIME_SETTINGS["school_name"] = new_name
        ctx.user_data["awaiting_school"] = False
        await update.message.reply_text(f"✅ نام آموزشگاه به «{new_name}» تغییر یافت.")

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(show_home, pattern=r"^home$"))
    app.add_handler(CallbackQueryHandler(on_enter, pattern=r"^enter$"))
    app.add_handler(CallbackQueryHandler(on_grade, pattern=r"^grade:"))
    app.add_handler(CallbackQueryHandler(on_subject, pattern=r"^subj:"))
    app.add_handler(CallbackQueryHandler(on_chapter, pattern=r"^ch:"))
    app.add_handler(CallbackQueryHandler(on_count, pattern=r"^q:"))
    app.add_handler(CallbackQueryHandler(admin_panel_cb, pattern=r"^admin_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMANDS, on_text))
    app.run_polling()

if __name__ == "__main__":
    main()
