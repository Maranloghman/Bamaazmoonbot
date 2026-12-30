import os, re, json, gzip, html, ast, time, asyncio, threading, requests, fitz
import google.generativeai as genai
import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
from game_engine import generate_game_package, create_game_html as create_adventure_game_html
from teacher_tools import generate_teacher_material, create_teacher_material_html
from assessment_tools import generate_descriptive_assessment, create_assessment_html
from question_validation import (is_supported_question_type, has_distinct_options, is_answer_index, is_true_false_answer, question_type_quotas, remaining_question_type_quotas, parse_requested_count, is_clear_question_text)
from document_intake import (extract_document_text, DocumentIntakeError,
                              is_upload_session_expired, validate_upload_size)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()
ADMIN_ID = os.environ.get("ADMIN_ID", "").strip()
GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
GH_REPO = os.environ.get("GH_REPO", "Maranloghman/Bamaazmoonbot").strip()

genai.configure(api_key=GEMINI_KEY)
MODEL_CANDIDATES = []
_env_model = os.environ.get("GEMINI_MODEL", "").strip()
if _env_model:
    MODEL_CANDIDATES.append(_env_model)
for _m in ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-2.0-flash"]:
    if _m not in MODEL_CANDIDATES:
        MODEL_CANDIDATES.append(_m)
GROQ_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-120b", "qwen/qwen3.6-27b"]

os.makedirs("cache", exist_ok=True)

GRADE_NAMES = {
    1: "پایه اول دبستان", 2: "پایه دوم دبستان", 3: "پایه سوم دبستان",
    4: "پایه چهارم دبستان", 5: "پایه پنجم دبستان", 6: "پایه ششم دبستان",
}
GRADE_SUBJECTS = {
    1: ["math", "farsi", "iq"],
    2: ["math", "farsi", "iq"],
    3: ["math", "farsi", "science", "social", "iq"],
    4: ["math", "farsi", "science", "social", "iq"],
    5: ["math", "farsi", "science", "social", "iq"],
    6: ["math", "farsi", "science", "social", "iq"],
}
SUBJECTS = {
    "math": {"label": "ریاضی"},
    "farsi": {"label": "فارسی"},
    "science": {"label": "علوم"},
    "social": {"label": "تعلیمات اجتماعی"},
    "iq": {"label": "هوش و استعداد تحلیلی"},
}
IQ_TOPICS = {
    "patterns": {"title": "الگوهای عددی و تصویری", "text": "تمرین‌های تشخیص قاعده و ادامه الگوهای عددی، شکلی و ترتیبی. از ساده به دشوار پیش برو و از محتوای متناسب با پایه استفاده کن."},
    "logic": {"title": "منطق و استدلال", "text": "تمرین‌های استدلال منطقی، رابطه‌یابی، نتیجه‌گیری از چند گزاره و حل مسئله‌های کوتاه متناسب با پایه."},
    "spatial": {"title": "تجسم فضایی", "text": "تمرین‌های تجسم فضایی، جهت‌یابی، چرخش ذهنی شکل‌ها، تشخیص قطعه‌ی گمشده و رابطه‌ی میان شکل‌ها متناسب با پایه."},
    "verbal": {"title": "هوش کلامی و رابطه واژه‌ها", "text": "تمرین‌های رابطه‌ی واژه‌ها، طبقه‌بندی معنایی، شباهت و تفاوت، واژه‌ی نامرتبط و استدلال کلامی متناسب با پایه."},
    "attention": {"title": "دقت و تمرکز", "text": "تمرین‌های توجه انتخابی، یافتن تفاوت‌ها، تشخیص جزئیات، جست‌وجوی دیداری و تمرکز متناسب با پایه."},
}

DIFF_LABELS = {"e": "آسان", "m": "متوسط", "h": "دشوار"}
DIFF_DESC = {"e": "سوالات پایه و مستقیم", "m": "سوالات چندمرحله‌ای و کاربردی", "h": "سوالات چالشی و ترکیبی"}
QTYPE_LABELS = {
    "mcq": "تستی (چهارگزینه‌ای)", "tf": "صحیح / غلط", "blank": "جای خالی",
    "short": "پاسخ کوتاه", "mix": "ترکیبی (همه انواع)", "ws": "کاربرگ",
}
MODE_LABELS = {
    "game": "بازی تعاملی", "tg": "آزمون تعاملی در تلگرام",
    "pdf": "نمونه سوال", "sum": "خلاصه", "worksheet": "طراحی کاربرگ",
    "lesson": "طرح درس", "content": "محتوای آموزشی",
}

BOOKS_INDEX = None
CHAPTERS_PRECOMPUTED = None
FONTS_REGISTERED = False
RUNTIME_SETTINGS = {"school_name": "آموزشگاه"}
AI_CACHE = {}
LAST_AI_CALL = 0.0
AI_CALL_LOCK = threading.Lock()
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
EN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
OPTION_LETTERS = ["الف", "ب", "ج", "د"]

def is_admin(uid): return bool(ADMIN_ID) and str(uid) == str(ADMIN_ID)
def to_fa_digits(t): return str(t).translate(FA_DIGITS)
def to_ascii_digits(t): return str(t).translate(EN_DIGITS)

_TERM = r"(?:[0-9]+\s+[0-9]+/[0-9]+|[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]+)?)"
_OP = r"[+\-×÷=<>≤≥≠±*/^−]"
_EXPR = f"{_TERM}(?:\\s*{_OP}\\s*{_TERM})+"
MATH_TOKEN_PAT = re.compile(f"(?<![0-9/])({_EXPR}|[0-9]+\\s+[0-9]+/[0-9]+|[0-9]+/[0-9]+)(?![0-9/])")

def normalize_math_text(s):
    s = to_ascii_digits(str(s or ""))
    s = s.replace("／", "/").replace("−", "-")
    s = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", s)
    s = re.sub(r"(\d)\s*و\s*(\d+\s*/\s*\d+)", r"\1 \2", s)
    s = re.sub(r"(\d)\s*/\s*(\d)", r"\1/\2", s)
    s = re.sub(r"(?<=\d)\u200c(?=\d)", " ", s)
    s = re.sub(r"(?<![\d/])(\d)-(?=\d+/\d+)", r"\1 ", s)
    s = re.sub(r"(?<=[0-9/])\s*([+×÷*=<>])\s*(?=[0-9])", r" \1 ", s)
    return re.sub(r"[ \t]+", " ", s).strip()

def fa(text):
    s = normalize_math_text(text).replace("\u00A0", " ")
    try: r = arabic_reshaper.reshape(s)
    except Exception: r = s
    try:
        try: d = get_display(r, base_dir="R")
        except TypeError: d = get_display(r)
    except Exception: d = r
    d = re.sub(r"[\u202A-\u202E\u2066-\u2069]", "", d)
    return d.translate(FA_DIGITS)

def fa_num(t): return to_fa_digits(str(t))

def split_tokens(text):
    s = normalize_math_text(text)
    out, pos = [], 0
    for m in MATH_TOKEN_PAT.finditer(s):
        if m.start() > pos:
            for w in s[pos:m.start()].split(): out.append(("word", w))
        out.append(("math", m.group(0)))
        pos = m.end()
    if pos < len(s):
        for w in s[pos:].split(): out.append(("word", w))
    return out

MATH_FONT_REG = "Vazirmatn-Regular"
MATH_FONT_BOLD = "Vazirmatn-Bold"

def parse_math_items(expr):
    s = normalize_math_text(expr)
    items, pos = [], 0
    pat = re.compile(r"(\d+)\s+(\d+)/(\d+)|(\d+)/(\d+)|√\s*(\d+)|(\d+(?:\.\d+)?)|([+\-×÷=<>≤≥≠±^])")
    for m in pat.finditer(s):
        if m.start() > pos:
            rest = s[pos:m.start()].strip()
            if rest: items.append(("text", rest))
        if m.group(1) and m.group(2) and m.group(3): items.append(("mixed", m.group(1), m.group(2), m.group(3)))
        elif m.group(4) and m.group(5): items.append(("frac", m.group(4), m.group(5)))
        elif m.group(6): items.append(("sqrt", m.group(6)))
        elif m.group(7): items.append(("num", m.group(7)))
        elif m.group(8): items.append(("op", m.group(8)))
        pos = m.end()
    if pos < len(s):
        rest = s[pos:].strip()
        if rest: items.append(("text", rest))
    return items

def measure_math(expr, fs, font_name, c):
    items = parse_math_items(expr); w_total, h_total, space = 0.0, fs * 1.25, fs * 0.25
    for idx, it in enumerate(items):
        if idx > 0: w_total += space
        kind = it[0]
        if kind in ("mixed", "frac"):
            sub_fs = fs * 0.72
            if kind == "mixed":
                _, whole, num, den = it
                w_whole = c.stringWidth(fa_num(whole), font_name, fs)
                w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
                w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
                w_total += w_whole + fs * 0.10 + max(w_num, w_den) + fs * 0.16
            else:
                _, num, den = it
                w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
                w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
                w_total += max(w_num, w_den) + fs * 0.16
            h_total = max(h_total, fs * 1.4)
        elif kind == "sqrt":
            _, num = it
            w_total += c.stringWidth("√", font_name, fs) + c.stringWidth(fa_num(num), font_name, fs) + fs * 0.1
        elif kind == "num":
            _, num = it; w_total += c.stringWidth(fa_num(num), font_name, fs)
        elif kind == "op":
            _, op = it; w_total += c.stringWidth(op, font_name, fs)
        else:
            _, txt = it; w_total += c.stringWidth(fa(txt), font_name, fs)
    return w_total, h_total

def draw_math_expr(c, x_left, y_center, expr, fs, font_name, color):
    items = parse_math_items(expr); space, sub_fs, x = fs * 0.25, fs * 0.72, x_left
    c.saveState(); c.setFillColor(color); c.setStrokeColor(color)
    for idx, it in enumerate(items):
        if idx > 0: x += space
        kind = it[0]
        if kind == "mixed":
            _, whole, num, den = it
            c.setFont(font_name, fs)
            w_whole = c.stringWidth(fa_num(whole), font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(whole)); x += w_whole + fs * 0.10
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_frac = max(w_num, w_den) + fs * 0.16; bar_y = y_center + fs * 0.02
            c.setLineWidth(max(0.8, fs * 0.07)); c.line(x, bar_y, x + w_frac, bar_y)
            c.setFont(font_name, sub_fs)
            c.drawCentredString(x + w_frac / 2, bar_y + fs * 0.14, fa_num(num))
            c.drawCentredString(x + w_frac / 2, bar_y - sub_fs * 0.88, fa_num(den))
            x += w_frac
        elif kind == "frac":
            _, num, den = it
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_frac = max(w_num, w_den) + fs * 0.16; bar_y = y_center + fs * 0.02
            c.setLineWidth(max(0.8, fs * 0.07)); c.line(x, bar_y, x + w_frac, bar_y)
            c.setFont(font_name, sub_fs)
            c.drawCentredString(x + w_frac / 2, bar_y + fs * 0.14, fa_num(num))
            c.drawCentredString(x + w_frac / 2, bar_y - sub_fs * 0.88, fa_num(den))
            x += w_frac
        elif kind == "sqrt":
            _, num = it; c.setFont(font_name, fs)
            c.drawString(x, y_center - fs * 0.32, "√"); x += c.stringWidth("√", font_name, fs)
            w_n = c.stringWidth(fa_num(num), font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(num))
            c.setLineWidth(max(0.7, fs * 0.06))
            c.line(x, y_center + fs * 0.48, x + w_n + fs * 0.06, y_center + fs * 0.48)
            x += w_n + fs * 0.06
        elif kind == "num":
            _, num = it; c.setFont(font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(num))
            x += c.stringWidth(fa_num(num), font_name, fs)
        elif kind == "op":
            _, op = it; c.setFont(font_name, fs)
            c.drawString(x, y_center - fs * 0.32, op); x += c.stringWidth(op, font_name, fs)
        else:
            _, txt = it; c.setFont(font_name, fs)
            t = fa(txt); c.drawString(x, y_center - fs * 0.32, t)
            x += c.stringWidth(t, font_name, fs)
    c.restoreState()

def measure_token(tok, font_name, font_size, c):
    kind, val = tok
    if kind == "math":
        w, h = measure_math(val, font_size, font_name, c); return ("math", val, w, h)
    w = c.stringWidth(fa(val), font_name, font_size); return ("word", val, w, font_size * 1.25)

def wrap_mixed_lines(text, font_name, font_size, max_width, c):
    tokens = split_tokens(text); space_w = font_size * 0.35
    measured = [measure_token(t, font_name, font_size, c) for t in tokens]
    lines, cur, cur_w = [], [], 0
    for item in measured:
        add_w = item[2] + (space_w if cur else 0)
        if cur_w + add_w > max_width and cur:
            lines.append(cur); cur = [item]; cur_w = item[2]
        else:
            cur.append(item); cur_w += add_w
    if cur: lines.append(cur)
    return lines

def line_height_for(line, font_size):
    h = font_size * 1.45
    for it in line:
        if it[0] == "math": h = max(h, it[3] + 4)
    return h

def draw_mixed_line(c, x_right, y_center, line, font_name, font_size, space_w=None, color=COLOR_TEXT):
    if space_w is None: space_w = font_size * 0.35
    x = x_right
    for it in line:
        if it[0] == "math":
            _, expr, w, h = it; draw_math_expr(c, x - w, y_center, expr, font_size, font_name, color); x -= w + space_w
        else:
            _, val, w, _ = it; c.setFont(font_name, font_size); c.setFillColor(color)
            c.drawString(x - w, y_center - font_size * 0.32, fa(val)); x -= w + space_w

def ensure_fonts():
    files = {
        FONT_REG: "https://raw.githubusercontent.com/rastikerdar/vazirmatn/master/fonts/ttf/Vazirmatn-Regular.ttf",
        FONT_BOLD: "https://raw.githubusercontent.com/rastikerdar/vazirmatn/master/fonts/ttf/Vazirmatn-Bold.ttf",
    }
    for path, url in files.items():
        if (not os.path.exists(path)) or (os.path.getsize(path) < 10000):
            try:
                r = requests.get(url, timeout=60); r.raise_for_status()
                with open(path, "wb") as f: f.write(r.content)
            except Exception as e: print("فونت:", e)

def register_fonts():
    global FONTS_REGISTERED
    if FONTS_REGISTERED: return
    ensure_fonts()
    pdfmetrics.registerFont(TTFont(MATH_FONT_REG, FONT_REG))
    pdfmetrics.registerFont(TTFont(MATH_FONT_BOLD, FONT_BOLD))
    FONTS_REGISTERED = True

def main_menu_keyboard(uid):
    rows = [
        [KeyboardButton("📝 طراحی آزمون"), KeyboardButton("📚 طرح درس")],
        [KeyboardButton("💡 محتوای آموزشی"), KeyboardButton("🧩 طراحی کاربرگ")],
        [KeyboardButton("🎮 بازی و فعالیت"), KeyboardButton("📊 ارزشیابی توصیفی")],
        [KeyboardButton("🔢 محتوای صفحه خاص"), KeyboardButton("ℹ️ راهنما")],
    ]
    if is_admin(uid):
        rows.append([KeyboardButton("🛠 ابزارها و مدیریت")])
    rows.append([KeyboardButton("🏠 منوی اصلی")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def load_books_index():
    global BOOKS_INDEX
    if BOOKS_INDEX is not None: return BOOKS_INDEX
    path = "data/books.json"
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f: BOOKS_INDEX = json.load(f); return BOOKS_INDEX
        except Exception: pass
    BOOKS_INDEX = {}; return BOOKS_INDEX

def load_precomputed_chapters():
    global CHAPTERS_PRECOMPUTED
    if CHAPTERS_PRECOMPUTED is not None: return CHAPTERS_PRECOMPUTED
    path = "data/chapters.json.gz"
    if os.path.exists(path):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f: CHAPTERS_PRECOMPUTED = json.load(f); return CHAPTERS_PRECOMPUTED
        except Exception: pass
    CHAPTERS_PRECOMPUTED = {}; return CHAPTERS_PRECOMPUTED

def find_book_id(grade, subject_key):
    index = load_books_index(); key = f"{grade}:{subject_key}"
    return index[key]["id"] if key in index else None

def get_book_data(book_id):
    pre = load_precomputed_chapters(); data = pre.get(str(book_id)) or pre.get(book_id)
    if not data: return {"chapters": [], "pages": []}
    if isinstance(data, list): return {"chapters": data, "pages": []}
    return {"chapters": data.get("chapters", []), "pages": data.get("pages", [])}

def get_ref_content(subj_key, grade, ref):
    if subj_key == "iq" and ref.startswith("iq:"):
        topic_key = ref.split(":", 1)[1]
        topic = IQ_TOPICS.get(topic_key)
        if not topic:
            raise Exception("حوزه هوش معتبر نیست.")
        return {"title": topic["title"], "text": topic["text"]}
    book_id = find_book_id(grade, subj_key)
    if not book_id: raise Exception("کتاب در کش پیدا نشد.")
    data = get_book_data(book_id)
    if ref.startswith("c"):
        idx = int(ref[1:]); chapters = data.get("chapters", [])
        if idx < 0 or idx >= len(chapters): raise Exception("فصل پیدا نشد.")
        ch = chapters[idx]; return {"title": ch["title"], "text": ch["text"]}
    if ref.startswith("p"):
        page_num = int(ref[1:]); pages = data.get("pages", [])
        if page_num < 1 or page_num > len(pages): raise Exception(f"شماره صفحه باید بین ۱ و {len(pages)} باشد.")
        txt = pages[page_num - 1]
        if len(txt) < 60: raise Exception("این صفحه متن کافی ندارد.")
        return {"title": f"صفحه {page_num}", "text": txt}
    if ref.startswith("mc") and len(ref) > 2:
        indices = [int(x) for x in ref[2:].split(",") if x.strip().isdigit()]
        chapters = data.get("chapters", [])
        chosen = []
        for idx in indices:
            if 0 <= idx < len(chapters): chosen.append(chapters[idx])
        if not chosen: raise Exception("فصلی انتخاب نشده است.")
        titles_list = [c["title"] for c in chosen]
        combined = []
        for c in chosen:
            combined.append(f"=== {c['title']} ===\n{c['text']}")
        preamble = "این متن شامل چند فصل است. سوالات را به‌طور متعادل بین فصل‌های زیر توزیع کن:\n" + "\n".join(f"- {t}" for t in titles_list)
        return {"title": "، ".join(titles_list)[:80], "text": preamble + "\n\n" + "\n\n".join(combined)}
    raise Exception("مرجع نامعتبر است.")

def clean_json_text(raw):
    s = (raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.MULTILINE | re.IGNORECASE)
    s = re.sub(r"```$", "", s, flags=re.MULTILINE)
    s = s.replace("“", '"').replace("”", '"').replace("’", "'")
    s = re.sub(r",\s*([\]}])", r"\1", s)
    return s.strip()

def extract_json_block(raw, open_ch="[", close_ch="]"):
    s = clean_json_text(raw); start, end = s.find(open_ch), s.rfind(close_ch)
    return s[start:end + 1] if start != -1 and end != -1 and end > start else s

def parse_json_safe(raw):
    for cand in (clean_json_text(raw), extract_json_block(raw, "[", "]"), extract_json_block(raw, "{", "}")):
        if not cand: continue
        try: return json.loads(cand)
        except Exception: pass
    cand = clean_json_text(raw)
    if "[" in cand and "]" not in cand: cand += "]"
    if "{" in cand and "}" not in cand: cand += "}"
    try: return ast.literal_eval(cand)
    except Exception: pass
    raise ValueError("خروجی JSON معتبر نبود")

def call_groq(prompt, json_mode=False):
    if not GROQ_KEY: raise Exception("GROQ_API_KEY تنظیم نشده")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_KEY}", "Content-Type": "application/json"}
    for model_name in GROQ_MODELS:
        try:
            payload = {"model": model_name, "messages": [{"role": "system", "content": "تو یک دستیار آموزشی دقیق هستی. فقط خروجی خواسته شده را بده."}, {"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 4096}
            if json_mode: payload["response_format"] = {"type": "json_object"}
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"].strip()
                if txt: return txt
            else:
                print("Groq error:", model_name, r.status_code, r.text[:200])
                if r.status_code in (401, 403):
                    raise RuntimeError(f"دسترسی Groq رد شد (HTTP {r.status_code}). کلید API و مجوز حساب را بررسی کنید.")
                if r.status_code == 429:
                    raise RuntimeError("محدودیت نرخ یا سهمیه Groq فعال شده است؛ بعداً دوباره تلاش کنید.")
        except RuntimeError:
            raise
        except Exception as e:
            print("Groq exception:", e)
    raise Exception("Groq هم جواب نداد")

def call_gemini_once(prompt, json_mode=False):
    last_err = None
    for model_name in MODEL_CANDIDATES:
        try:
            m = genai.GenerativeModel(model_name)
            gen_cfg = {"temperature": 0.2, "max_output_tokens": 4096}
            if json_mode: gen_cfg["response_mime_type"] = "application/json"
            resp = m.generate_content(prompt, generation_config=gen_cfg, request_options={"timeout": 50})
            txt = (resp.text or "").strip()
            if txt: return txt
        except Exception as e:
            last_err = e; print("Gemini error:", model_name, str(e)[:150])
    raise last_err if last_err else Exception("Gemini جواب نداد")

def call_ai(prompt, json_mode=False):
    global LAST_AI_CALL
    cache_key = str(hash(prompt))
    with AI_CALL_LOCK:
        if cache_key in AI_CACHE:
            return AI_CACHE[cache_key]
        wait_s = 3 - (time.time() - LAST_AI_CALL)
        if wait_s > 0:
            time.sleep(wait_s)
        LAST_AI_CALL = time.time()
        try:
            txt = call_gemini_once(prompt, json_mode=json_mode)
        except Exception as e:
            print("Gemini failed, switching to Groq...", str(e)[:150])
            txt = call_groq(prompt, json_mode=json_mode)
        AI_CACHE[cache_key] = txt
        return txt

def normalize_question_item(q):
    if not isinstance(q, dict): return None
    qtype = str(q.get("type", "mcq")).strip().lower()
    if not is_supported_question_type(qtype): return None
    qtext = normalize_math_text(str(q.get("q", "")).strip())
    if not is_clear_question_text(qtext): return None
    explain = normalize_math_text(str(q.get("explain", "")).strip())
    opts, ans = q.get("options", []), q.get("answer", None)
    if qtype == "mcq":
        if not isinstance(opts, list) or len(opts) != 4: return None
        cleaned = []
        for o in opts:
            o = re.sub(r"^\s*(?:[الفبجد]\s*[\)\-\.])\s*", "", str(o).strip())
            cleaned.append(normalize_math_text(o))
        if not has_distinct_options(cleaned) or not is_answer_index(ans, 4): return None
        return {"type": "mcq", "q": qtext, "options": cleaned, "answer": ans, "explain": explain}
    if qtype == "tf":
        if isinstance(ans, str):
            a_low = to_ascii_digits(ans.strip()).lower()
            if a_low in ("true", "درست", "صحیح", "1", "بله"): ans = 0
            elif a_low in ("false", "غلط", "نادرست", "0", "خیر"): ans = 1
        if not is_true_false_answer(ans): return None
        return {"type": "tf", "q": qtext, "options": ["صحیح", "غلط"], "answer": ans, "explain": explain}
    if ans is None: return None
    ans_txt = normalize_math_text(str(ans).strip())
    if not ans_txt: return None
    return {"type": qtype, "q": qtext, "options": [], "answer": ans_txt, "explain": explain}

def _question_identity(q):
    """Stable identity used to reject repeated questions across generation attempts."""
    value = normalize_math_text(str(q.get("q", ""))).strip().lower()
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[؟?!.,،؛:؛]+$", "", value)
    return value

def _difficulty_rubric(difficulty):
    key = str(difficulty or "m").lower()
    if key in ("e", "easy", "آسان"):
        return ("آسان", "هر سوال فقط یک مهارت یا مفهوم پایه را بسنجد؛ مستقیم و روشن باشد؛ "
                "با یک مرحله حل شود؛ از دام‌های گمراه‌کننده و محاسبات سنگین استفاده نشود.")
    if key in ("h", "hard", "دشوار"):
        return ("دشوار", "نیازمند تحلیل، استدلال یا دست‌کم دو مرحله مرتبط باشد؛ "
                "می‌تواند دو مفهوم آموخته‌شده همین مبحث را ترکیب کند؛ اما خارج از محتوای منبع، "
                "وابسته به اطلاعات ناگفته یا دارای ابهام نباشد.")
    return ("متوسط", "کاربرد مفهوم در موقعیتی تازه یا حل در حداکثر دو مرحله را بسنجد؛ "
            "به استدلال کوتاه نیاز داشته باشد؛ نه صرفاً حفظی و نه فراتر از سطح کتاب باشد.")

def generate_questions_mixed(grade, book_title, title, text, n, difficulty, qtype_mode):
    requested = parse_requested_count(n, 50, "سوال")
    if type(grade) is not int or grade not in GRADE_NAMES:
        raise ValueError("پایه تحصیلی باید یکی از پایه‌های اول تا ششم باشد.")
    if not str(book_title or "").strip() or not str(title or "").strip():
        raise ValueError("نام کتاب و مبحث باید مشخص باشد.")
    snippet = str(text or "").strip()[:7000]
    if not snippet:
        raise ValueError("متن منبع برای طراحی سوال خالی است.")
    if difficulty not in ("e", "m", "h", "easy", "hard", "آسان", "متوسط", "دشوار"):
        raise ValueError("سطح دشواری انتخاب‌شده معتبر نیست.")
    diff_label, diff_rubric = _difficulty_rubric(difficulty)
    diff_display = DIFF_LABELS.get(difficulty, diff_label)
    type_labels = {
        "mcq": 'فقط چهارگزینه‌ای با type="mcq"؛ دقیقاً چهار گزینه و answer عددی ۰ تا ۳.',
        "tf": 'فقط صحیح/غلط با type="tf"؛ answer برابر ۰ برای صحیح و ۱ برای غلط.',
        "blank": 'فقط جای‌خالی با type="blank"؛ جای خالی در صورت نیاز با «.......» مشخص شود و answer پاسخ مورد انتظار باشد.',
        "short": 'فقط پاسخ‌کوتاه با type="short"؛ answer پاسخ کوتاه و دقیق باشد.',
        "mix": "ترکیبی متوازن از mcq، tf، blank و short؛ تا حد امکان از هر چهار نوع استفاده کن."
    }
    if qtype_mode not in type_labels:
        raise ValueError("نوع سوال انتخاب‌شده پشتیبانی نمی‌شود.")

    collected = []
    seen = set()
    last_error = None
    max_attempts = 7
    mixed_targets = question_type_quotas(requested) if qtype_mode == "mix" else {}
    mixed_counts = {kind: 0 for kind in mixed_targets}

    for attempt in range(max_attempts):
        remaining = requested - len(collected)
        if remaining <= 0:
            break
        batch_size = min(remaining, 4)
        previous = [item["q"] for item in collected]
        previous_text = "\n".join(f"- {item}" for item in previous) if previous else "هنوز سوالی تولید نشده است."
        remaining_types = remaining_question_type_quotas(mixed_targets, mixed_counts) if mixed_targets else {}
        mix_instruction = (
            "سهمیه باقی‌مانده نوع سؤال‌ها را دقیقاً رعایت کن: " +
            "، ".join(f"{kind}={count}" for kind, count in remaining_types.items() if count > 0) +
            ". از نوعی که سهمیه‌اش صفر است سؤال نساز."
            if mixed_targets else ""
        )
        prompt = f"""نقش تو: طراح حرفه‌ای سوالات آموزشی و ارزشیابی برای دانش‌آموزان {GRADE_NAMES.get(grade, str(grade))}.
منبع: کتاب «{book_title}»، مبحث «{title}».
از متن منبع فقط سوال‌های مرتبط و قابل پاسخ بساز.
تعداد موردنیاز در این نوبت: دقیقاً {batch_size} سوال جدید. در هر پاسخ فقط همین تعداد را تولید کن تا ساختار JSON کامل بماند.
سطح انتخاب‌شده توسط کاربر: {diff_display}.
معیار الزامی سطح دشواری: {diff_rubric}
نوع سوال: {type_labels[qtype_mode]}
{mix_instruction}

کنترل کیفیت الزامی:
- سطح واژگان، طول صورت سوال، دانش پیش‌نیاز و پیچیدگی محاسبه دقیقاً متناسب با پایه تحصیلی باشد.
- دشواری واقعی سوال با سطح انتخاب‌شده منطبق باشد؛ فقط برچسب دشوار/آسان کافی نیست.
- سوال‌ها از بخش‌های مختلف متن و مهارت‌های متفاوت مبحث انتخاب شوند؛ یک مفهوم را با تغییر عدد چندبار تکرار نکن.
- صورت سوال روشن، مستقل، بدون چندبرداشتی و دارای داده کافی باشد.
- پاسخ صحیح را با دقت بررسی کن؛ در تستی فقط یک گزینه صحیح و سه گزینه انحرافی معقول و هم‌سطح قرار بده.
- سوال خارج از متن یا نیازمند دانسته‌ای که در پایه تدریس نشده نساز.
- سوال‌های زیر قبلاً تولید شده‌اند؛ هیچ‌کدام را تکرار یا با تغییر جزئی عبارت بازنویسی نکن:
{previous_text}

خروجی فقط JSON معتبر و بدون توضیح اضافه، با ساختار:
{{"questions":[{{"type":"mcq","q":"متن سوال","options":["گزینه ۱","گزینه ۲","گزینه ۳","گزینه ۴"],"answer":0,"explain":"دلیل کوتاه پاسخ"}}]}}
برای tf از options لازم نیست و answer باید ۰ یا ۱ باشد. برای blank و short مقدار answer متنی باشد. توضیح هر پاسخ حداکثر یک جمله کوتاه باشد.
متن منبع:
{snippet}
"""
        try:
            raw = call_ai(prompt, json_mode=True)
            data = parse_json_safe(raw)
            if isinstance(data, dict):
                data = data.get("questions") or data.get("items") or []
            if not isinstance(data, list):
                raise ValueError("ساختار فهرست سوال‌ها معتبر نیست.")

            added = 0
            for item in data:
                if not isinstance(item, dict):
                    continue
                raw_type = str(item.get("type", "mcq")).strip().lower()
                if qtype_mode != "mix" and raw_type != qtype_mode:
                    continue
                if qtype_mode == "mix" and (
                    raw_type not in mixed_targets or mixed_counts.get(raw_type, 0) >= mixed_targets[raw_type]
                ):
                    continue
                normalized = normalize_question_item(item)
                if not normalized:
                    continue
                identity = _question_identity(normalized)
                if not identity or identity in seen:
                    continue
                seen.add(identity)
                collected.append(normalized)
                if qtype_mode == "mix":
                    mixed_counts[raw_type] += 1
                added += 1
                if len(collected) >= requested:
                    break
            if added == 0:
                last_error = ValueError("مدل در این تلاش سوال معتبر و غیرتکراری تولید نکرد.")
        except Exception as exc:
            last_error = exc
            print("Mixed question generation attempt", attempt + 1, "failed:", str(exc)[:200])

    if len(collected) != requested:
        detail = f" پس از {max_attempts} تلاش، {len(collected)} سوال معتبر از {requested} سوال تولید شد."
        if last_error:
            detail += f" علت آخر: {str(last_error)[:160]}"
        raise ValueError("تعداد سوال معتبر کامل نشد." + detail)
    return collected

def _worksheet_exercise_identity(item):
    try:
        normalized = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        normalized = str(item)
    normalized = normalize_math_text(normalized).strip().lower()
    return re.sub(r"\s+", " ", normalized)

def generate_worksheet_data(grade, book_title, title, text, n, difficulty):
    requested = parse_requested_count(n, 30, "تمرین")
    if type(grade) is not int or grade not in GRADE_NAMES:
        raise ValueError("پایه تحصیلی باید یکی از پایه‌های اول تا ششم باشد.")
    if not str(book_title or "").strip() or not str(title or "").strip():
        raise ValueError("نام کتاب و مبحث باید مشخص باشد.")
    snippet = str(text or "").strip()[:7000]
    if not snippet:
        raise ValueError("متن منبع برای طراحی کاربرگ خالی است.")
    if difficulty not in ("e", "m", "h", "easy", "hard", "آسان", "متوسط", "دشوار"):
        raise ValueError("سطح دشواری انتخاب‌شده معتبر نیست.")
    diff_label, diff_rubric = _difficulty_rubric(difficulty)
    collected = []
    seen = set()
    guide = ""
    examples = []
    last_error = None
    max_attempts = 4

    for attempt in range(max_attempts):
        remaining = requested - len(collected)
        if remaining <= 0:
            break
        previous = "\n".join(
            "- " + _worksheet_exercise_identity(item)[:350] for item in collected
        ) if collected else "هنوز تمرینی تولید نشده است."
        prompt = f"""تو آموزگار و طراح کاربرگ برای دانش‌آموزان {GRADE_NAMES.get(grade, str(grade))} هستی.
برای کتاب «{book_title}» و مبحث «{title}» دقیقاً {remaining} تمرین جدید تولید کن.
سطح درخواستی: {diff_label}.
معیار دشواری: {diff_rubric}
تمرین‌ها باید متنوع، قابل اجرا، دقیق و متناسب با سن و پایه باشند.
حداقل دو نوع متفاوت از blank، compute، problem، match، order، draw و truefalse استفاده کن.
پاسخ یا دستور تمرین باید روشن باشد؛ داده ناقص، پاسخ چندپهلو یا محتوای خارج از مبحث نساز.
تمرین‌های قبلی را تکرار نکن و با تغییر اعداد یا عبارت، همان تمرین را دوباره ارائه نده:
{previous}

خروجی فقط JSON معتبر با کلیدهای guide، examples و exercises.
نمونه ساختار:
{{"guide":"راهنمای کوتاه","examples":[{{"q":"نمونه حل‌شده","a":"پاسخ"}}],"exercises":[{{"type":"blank","q":"...","answer":"..."}},{{"type":"compute","q":"...","answer":"..."}},{{"type":"problem","q":"...","answer":"..."}},{{"type":"match","left":["..."],"right":["..."]}},{{"type":"order","items":["..."],"q":"..."}},{{"type":"draw","q":"..."}},{{"type":"truefalse","q":"...","answer":true}}]}}
برای ریاضی از نمادهای استاندارد، کسر a/b و عدد مخلوط با فاصله استفاده کن.
متن منبع:
{snippet}
"""
        try:
            raw = call_ai(prompt, json_mode=True)
            data = parse_json_safe(raw)
            if not isinstance(data, dict):
                raise ValueError("ساختار کاربرگ نامعتبر است.")
            if not guide:
                guide = normalize_math_text(str(data.get("guide", "")).strip())
            if not examples and isinstance(data.get("examples"), list):
                examples = [
                    {"q": normalize_math_text(str(x.get("q", "")).strip()),
                     "a": normalize_math_text(str(x.get("a", "")).strip())}
                    for x in data.get("examples", [])
                    if isinstance(x, dict) and str(x.get("q", "")).strip()
                ][:4]
            exercises = data.get("exercises", [])
            if not isinstance(exercises, list):
                raise ValueError("فهرست تمرین‌ها معتبر نیست.")
            added = 0
            for item in exercises:
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("type", "")).strip().lower()
                if kind not in ("blank", "compute", "problem", "match", "order", "draw", "truefalse"):
                    continue
                has_content = bool(str(item.get("q", "")).strip()) or (
                    kind == "match" and isinstance(item.get("left"), list) and isinstance(item.get("right"), list)
                ) or (kind == "order" and isinstance(item.get("items"), list))
                if not has_content:
                    continue
                identity = _worksheet_exercise_identity(item)
                if not identity or identity in seen:
                    continue
                seen.add(identity)
                collected.append(item)
                added += 1
                if len(collected) >= requested:
                    break
            if added == 0:
                last_error = ValueError("تمرین معتبر و غیرتکراری دریافت نشد.")
        except Exception as exc:
            last_error = exc
            print("Worksheet generation attempt", attempt + 1, "failed:", str(exc)[:200])

    if len(collected) != requested:
        detail = f" پس از {max_attempts} تلاش، {len(collected)} تمرین معتبر از {requested} تمرین تولید شد."
        if last_error:
            detail += f" علت آخر: {str(last_error)[:160]}"
        raise ValueError("تعداد تمرین معتبر کامل نشد." + detail)

    return {"guide": guide, "examples": examples, "exercises": collected}

def generate_summary_data(grade, book_title, title, text):
    snippet = text[:4500]
    prompt = f"""تو یک معلم {GRADE_NAMES.get(grade, str(grade))} هستی.
از متن زیر (کتاب «{book_title}»، بخش «{title}») خلاصه کوتاه، ۵ نکته کلیدی و ۳ سوال خودآزمایی بساز.
خروجی فقط JSON: {{"summary":"...","key_points":["..."],"self_test":[{{"q":"...","a":"..."}}]}}
متن:
{snippet}
"""
    raw = call_ai(prompt, json_mode=True)
    try:
        data = parse_json_safe(raw)
        if not isinstance(data, dict): raise ValueError("ساختار خلاصه نامعتبر")
        return {
            "summary": normalize_math_text(str(data.get("summary", "")).strip()),
            "key_points": [normalize_math_text(str(x).strip()) for x in data.get("key_points", [])][:7],
            "self_test": [{"q": normalize_math_text(str(i.get("q",""))), "a": normalize_math_text(str(i.get("a","")))} for i in data.get("self_test", []) if isinstance(i, dict) and i.get("q")][:5],
        }
    except Exception as e:
        print("Summary JSON parse error:", e)
        return {"summary": normalize_math_text(clean_json_text(raw)[:800]), "key_points": [], "self_test": []}

def math_to_latex(expr):
    s = to_ascii_digits(str(expr or ""))
    s = re.sub(r"√\s*\(([^)]+)\)", r"\\sqrt{\1}", s)
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"\\sqrt{\1}", s)
    s = re.sub(r"(?<![\d.])(\d+)\s+(\d+)/(\d+)(?![\d.])", r"\1\\frac{\2}{\3}", s)
    s = re.sub(r"(?<![\d.])(\d+)/(\d+)(?![\d.])", r"\\frac{\1}{\2}", s)
    for ch, exp in [("²","2"),("³","3"),("⁴","4"),("⁰","0"),("¹","1")]: s = s.replace(ch, f"^{exp}")
    s = re.sub(r"\^(\d+)", r"^{\1}", s)
    for a, b in [("×"," \\times "),("÷"," \\div "),("·"," \\cdot "),("≤"," \\leq "),("≥"," \\geq "),("≠"," \\neq "),("±"," \\pm "),("≈"," \\approx "),("∞"," \\infty ")]: s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()

def html_math_text(text):
    s = normalize_math_text(text); parts, pos = [], 0
    def esc(t): return to_fa_digits(html.escape(t, quote=False))
    for m in MATH_TOKEN_PAT.finditer(s):
        if m.start() > pos: parts.append(esc(s[pos:m.start()]))
        latex = math_to_latex(m.group(0))
        if latex:
            safe = latex.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
            parts.append(f'<span class="math">\\({safe}\\)</span>')
        pos = m.end()
    if pos < len(s): parts.append(esc(s[pos:]))
    return "".join(parts)

KATEX_HEAD = """
<link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet" type="text/css" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/contrib/auto-render.min.js"></script>
"""

def create_summary_html(out_path, grade_label, subject_label, title, data):
    summary_html = html_math_text(data.get("summary", "")); key_points, self_test = data.get("key_points", []), data.get("self_test", [])
    points_html = "".join(f'<li><span class="point-num">{to_fa_digits(i)}</span><div class="point-text">{html_math_text(pt)}</div></li>' for i, pt in enumerate(key_points, 1))
    quiz_html = "".join(f'<details class="quiz-item"><summary>{to_fa_digits(i)}. {html_math_text(item.get("q",""))}</summary><div class="answer">✅ {html_math_text(item.get("a",""))}</div></details>' for i, item in enumerate(self_test, 1))
    full_title = html.escape(f"{subject_label} - {grade_label} - {title}", quote=False)
    html_content = f"""<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{full_title}</title>{KATEX_HEAD}
<script>window.addEventListener('DOMContentLoaded',function(){{if(window.renderMathInElement){{renderMathInElement(document.body,{{delimiters:[{{left:'\\\\(',right:'\\\\)',display:false}}]}});}}}});</script>
<style>:root{{--primary:#1E3A8A;--accent:#2563EB;--gold:#D97706;--gold-light:#FEF3C7;--green:#059669;--green-bg:#ECFDF5;--green-border:#A7F3D0;--bg:#F1F5F9;--card:#FFFFFF;--text:#1E293B;--muted:#64748B;--border:#CBD5E1}}*{{box-sizing:border-box;margin:0;padding:0}}body{{font-family:'Vazirmatn',Tahoma,sans-serif;background:var(--bg);color:var(--text);line-height:1.9;padding:16px}}.container{{max-width:720px;margin:0 auto}}.math{{direction:ltr;unicode-bidi:isolate}}.header{{background:linear-gradient(135deg,var(--primary),var(--accent));color:#fff;border-radius:16px;padding:22px 20px;margin-bottom:20px;position:relative;overflow:hidden;box-shadow:0 8px 20px rgba(30,58,138,.25)}}.header::before{{content:"";position:absolute;right:0;top:0;bottom:0;width:10px;background:var(--gold)}}.header h1{{font-size:1.25rem;margin-bottom:6px}}.header p{{font-size:.9rem;color:#DBEAFE}}.badge{{display:inline-block;background:var(--gold-light);color:var(--gold);font-size:.75rem;font-weight:bold;padding:3px 10px;border-radius:20px;margin-top:8px}}.card{{background:var(--card);border-radius:14px;padding:18px;margin-bottom:18px;border:1px solid var(--border);box-shadow:0 3px 10px rgba(0,0,0,.03)}}.section-title{{font-size:1.05rem;color:var(--primary);margin-bottom:12px;padding-bottom:8px;border-bottom:2px solid var(--gold);display:inline-block}}.summary-text{{font-size:.96rem;text-align:justify}}.key-points{{list-style:none}}.key-points li{{display:flex;align-items:flex-start;gap:12px;background:#F8FAFC;border-radius:10px;padding:10px 12px;margin-bottom:8px;border:1px solid #E2E8F0}}.point-num{{background:var(--accent);color:#fff;min-width:26px;height:26px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:.85rem;font-weight:bold;margin-top:3px}}details.quiz-item{{background:#F8FAFC;border:1px solid var(--border);border-radius:12px;margin-bottom:10px;overflow:hidden}}details.quiz-item[open]{{background:var(--green-bg);border-color:var(--green-border)}}details.quiz-item summary{{cursor:pointer;padding:13px 15px;font-weight:bold;font-size:.95rem;list-style:none;display:flex;justify-content:space-between;align-items:center}}details.quiz-item summary::-webkit-details-marker{{display:none}}details.quiz-item summary::after{{content:"مشاهده جواب 👇";font-size:.75rem;color:var(--accent);background:#EFF6FF;padding:3px 9px;border-radius:15px;white-space:nowrap}}details.quiz-item[open] summary::after{{content:"بستن جواب 👆";color:var(--green);background:#D1FAE5}}.answer{{padding:10px 15px 14px;font-size:.92rem;color:#065F46;border-top:1px dashed var(--green-border)}}.footer-note{{text-align:center;color:var(--muted);font-size:.8rem;margin-top:10px}}</style></head><body><div class="container"><div class="header"><h1>📘 {html_math_text(subject_label)} - {html_math_text(title)}</h1><p>{html_math_text(grade_label)}</p><span class="badge">✦ طراحی هوشمند ✦</span></div><div class="card"><h2 class="section-title">📝 خلاصهٔ کوتاه</h2><p class="summary-text">{summary_html}</p></div>"""
    if points_html: html_content += f'<div class="card"><h2 class="section-title">💡 نکات کلیدی</h2><ul class="key-points">{points_html}</ul></div>'
    if quiz_html: html_content += f'<div class="card"><h2 class="section-title">❓ سوالات خودآزمایی</h2>{quiz_html}</div>'
    html_content += '<p class="footer-note">ربات هوشمند طراحی سوال | برای مشاهده جواب روی آن بزنید</p></div></body></html>'
    with open(out_path, "w", encoding="utf-8") as f: f.write(html_content)
    return out_path

def create_game_html(out_path, grade_label, subject_label, title, questions):
    safe_title = html.escape(f"{subject_label} - {grade_label} - {title}", quote=False)
    js_questions = [{"type": q["type"], "q": html_math_text(q["q"]), "options": [html_math_text(o) for o in q.get("options", [])], "answer": q["answer"], "explain": html_math_text(q.get("explain", ""))} for q in questions]
    questions_json = json.dumps(js_questions, ensure_ascii=False).replace("</", "<\\/")
    # game template (shortened but complete)
    html_content = f"""<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{safe_title}</title>{KATEX_HEAD}<style>:root{{--primary:#1E3A8A;--accent:#2563EB;--gold:#D97706;--gold-light:#FEF3C7;--green:#059669;--green-bg:#ECFDF5;--red:#DC2626;--red-bg:#FEF2F2;--bg:#F1F5F9;--card:#FFFFFF;--text:#1E293B;--muted:#64748B;--border:#CBD5E1}}*{{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}}body{{font-family:'Vazirmatn',Tahoma,sans-serif;background:var(--bg);color:var(--text);line-height:1.8;padding:14px;min-height:100vh;display:flex;align-items:flex-start;justify-content:center}}.math{{direction:ltr;unicode-bidi:isolate}}.app{{width:100%;max-width:680px}}.top-header{{background:linear-gradient(135deg,var(--primary),var(--accent));color:#fff;border-radius:16px;padding:18px;margin-bottom:14px;box-shadow:0 8px 20px rgba(30,58,138,.25);position:relative;overflow:hidden}}.top-header::before{{content:"";position:absolute;right:0;top:0;bottom:0;width:8px;background:var(--gold)}}.top-header h1{{font-size:1.15rem}}.top-header p{{font-size:.82rem;color:#DBEAFE;margin-top:4px}}.pill{{display:inline-block;background:var(--gold-light);color:var(--gold);font-size:.72rem;font-weight:bold;padding:2px 10px;border-radius:14px;margin-top:6px}}.card{{background:var(--card);border-radius:16px;padding:18px;border:1px solid var(--border);box-shadow:0 4px 14px rgba(0,0,0,.04);margin-bottom:14px}}.bar-wrap{{background:#E2E8F0;height:10px;border-radius:10px;overflow:hidden;margin-bottom:14px}}.bar-fill{{height:100%;width:0%;background:linear-gradient(90deg,var(--accent),var(--gold));transition:width .35s;border-radius:10px}}.stats{{display:flex;justify-content:space-between;font-size:.85rem;color:var(--muted);margin-bottom:12px;font-weight:bold}}.type-badge{{display:inline-block;background:#EFF6FF;color:var(--accent);font-size:.75rem;font-weight:bold;padding:3px 10px;border-radius:12px;margin-bottom:10px;border:1px solid #BFDBFE}}.q-text{{font-size:1.08rem;font-weight:bold;margin-bottom:16px;line-height:1.9}}.options{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}@media(max-width:480px){{.options{{grid-template-columns:1fr}}}}.opt-btn{{display:flex;align-items:center;gap:10px;background:#EFF6FF;border:1.5px solid #BFDBFE;border-radius:12px;padding:12px;cursor:pointer;font-family:inherit;font-size:1rem;color:var(--text);text-align:right;width:100%}}.opt-btn .ltr-badge{{min-width:30px;height:30px;border-radius:50%;background:var(--accent);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:bold;font-size:.85rem;flex-shrink:0}}.opt-btn.correct{{background:var(--green-bg);border-color:var(--green)}}.opt-btn.correct .ltr-badge{{background:var(--green)}}.opt-btn.wrong{{background:var(--red-bg);border-color:var(--red)}}.opt-btn.wrong .ltr-badge{{background:var(--red)}}.opt-btn:disabled{{opacity:.92}}.input-area{{display:flex;gap:8px;margin-top:6px}}.txt-input{{flex:1;font-family:inherit;font-size:1rem;padding:11px;border-radius:12px;border:1.5px solid var(--border);background:#F8FAFC;color:var(--text);text-align:center}}.btn{{font-family:inherit;font-weight:bold;font-size:.95rem;border:none;border-radius:12px;padding:11px 18px;cursor:pointer}}.btn-primary{{background:var(--accent);color:#fff}}.btn-green{{background:var(--green);color:#fff}}.btn-ghost{{background:#E2E8F0;color:var(--text)}}.btn-full{{width:100%;margin-top:10px}}.feedback{{margin-top:14px;padding:12px;border-radius:12px;font-size:.95rem;display:none}}.feedback.show{{display:block}}.feedback.ok{{background:var(--green-bg);border:1px solid #A7F3D0;color:#065F46}}.feedback.no{{background:var(--red-bg);border:1px solid #FECACA;color:#991B1B}}.result-card{{text-align:center}}.trophy{{font-size:3rem}}.score-big{{font-size:2rem;font-weight:bold;color:var(--primary);margin:8px 0}}.hidden{{display:none!important}}</style></head><body><div class="app"><div class="top-header"><h1>🎮 بازی تعاملی — {safe_title}</h1><p>تعداد سوال: {to_fa_digits(len(questions))}</p><span class="pill">✦ ربات هوشمند طراحی سوال ✦</span></div><div id="start-screen" class="card result-card"><div class="trophy">🚀</div><h2 style="color:var(--primary)">آماده‌ای برای شروع؟</h2><button class="btn btn-primary btn-full" onclick="startGame()">شروع بازی ▶️</button></div><div id="game-screen" class="hidden"><div class="card"><div class="bar-wrap"><div id="bar-fill" class="bar-fill"></div></div><div class="stats"><span id="progress-txt">سوال ۱</span><span id="score-txt">امتیاز: ۰</span></div><div id="type-badge" class="type-badge"></div><div id="q-text" class="q-text"></div><div id="options-area" class="options"></div><div id="input-area" class="input-area hidden"><input id="txt-answer" class="txt-input" placeholder="پاسخ..." autocomplete="off"><button id="submit-btn" class="btn btn-primary" onclick="submitTextAnswer()">ثبت</button></div><div id="feedback" class="feedback"></div><button id="next-btn" class="btn btn-green btn-full hidden" onclick="nextQuestion()">سوال بعدی ➡️</button></div></div><div id="result-screen" class="card result-card hidden"><div id="trophy" class="trophy">🏆</div><h2>پایان بازی!</h2><div id="score-big" class="score-big"></div><div id="score-sub" class="score-sub"></div><button class="btn btn-primary btn-full" onclick="restartGame()">🔄 بازی مجدد</button></div></div><script>const QUESTIONS={questions_json};const LETTERS=["الف","ب","ج","د"];let currentIdx=0,score=0,answered=false;function toFa(n){{return String(n).replace(/[0-9]/g,d=>"۰۱۲۳۴۵۶۷۸۹"[d]);}}function normalizeAns(t){{return String(t||"").replace(/[۰-۹]/g,d=>"۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[يى]/g,"ی").replace(/ك/g,"ک").replace(/[\s\u200c]+/g,"").replace(/[،,.;؛!؟?]/g,"").toLowerCase();}}function renderMathIn(el){{if(window.renderMathInElement){{try{{renderMathInElement(el,{{delimiters:[{{left:"\\\\(",right:"\\\\)",display:false}}]}});}}catch(e){{}}}}}}function startGame(){{document.getElementById("start-screen").classList.add("hidden");document.getElementById("game-screen").classList.remove("hidden");currentIdx=0;score=0;renderQuestion();}}function renderQuestion(){{answered=false;const q=QUESTIONS[currentIdx],total=QUESTIONS.length;document.getElementById("bar-fill").style.width=((currentIdx/total)*100)+"%";document.getElementById("progress-txt").textContent="سوال "+toFa(currentIdx+1)+" از "+toFa(total);document.getElementById("score-txt").textContent="امتیاز: "+toFa(score);const typeNames={{mcq:"چهارگزینه‌ای",tf:"صحیح / غلط",blank:"جای خالی",short:"پاسخ کوتاه"}};document.getElementById("type-badge").textContent=typeNames[q.type]||"سوال";const qTextEl=document.getElementById("q-text");qTextEl.innerHTML=q.q;renderMathIn(qTextEl);const optionsArea=document.getElementById("options-area"),inputArea=document.getElementById("input-area"),feedback=document.getElementById("feedback"),nextBtn=document.getElementById("next-btn");feedback.className="feedback";feedback.innerHTML="";nextBtn.classList.add("hidden");optionsArea.innerHTML="";inputArea.classList.add("hidden");if(q.type==="mcq"||q.type==="tf"){{optionsArea.classList.remove("hidden");q.options.forEach((opt,idx)=>{{const btn=document.createElement("button");btn.className="opt-btn";const badgeSpan=document.createElement("span");badgeSpan.className="ltr-badge";badgeSpan.textContent=q.type==="tf"?(idx===0?"✓":"✗"):(LETTERS[idx]||idx+1);const txtSpan=document.createElement("span");txtSpan.innerHTML=opt;btn.appendChild(badgeSpan);btn.appendChild(txtSpan);btn.onclick=()=>answerChoice(idx);optionsArea.appendChild(btn);renderMathIn(btn);}});}}else{{inputArea.classList.remove("hidden");const inp=document.getElementById("txt-answer");inp.value="";inp.disabled=false;document.getElementById("submit-btn").disabled=false;setTimeout(()=>inp.focus(),150);}}}}function answerChoice(chosenIdx){{if(answered)return;answered=true;const q=QUESTIONS[currentIdx],correct=q.answer;document.querySelectorAll("#options-area .opt-btn").forEach((b,idx)=>{{b.disabled=true;if(idx===correct)b.classList.add("correct");if(idx===chosenIdx&&chosenIdx!==correct)b.classList.add("wrong");}});const isOk=chosenIdx===correct;if(isOk)score++;showFeedback(isOk,q);}}function submitTextAnswer(){{if(answered)return;const inp=document.getElementById("txt-answer");const val=inp.value.trim();if(!val)return;answered=true;inp.disabled=true;document.getElementById("submit-btn").disabled=true;const q=QUESTIONS[currentIdx];const isOk=normalizeAns(val)===normalizeAns(q.answer)||(normalizeAns(q.answer).length>=2&&normalizeAns(val).includes(normalizeAns(q.answer)));if(isOk)score++;showFeedback(isOk,q);}}function showFeedback(isOk,q){{const feedback=document.getElementById("feedback"),nextBtn=document.getElementById("next-btn");document.getElementById("score-txt").textContent="امتیاز: "+toFa(score);feedback.className="feedback show "+(isOk?"ok":"no");let ansText=q.type==="mcq"?("پاسخ درست: "+(LETTERS[q.answer]||"")+") "+q.options[q.answer]):q.type==="tf"?("پاسخ درست: "+q.options[q.answer]):("پاسخ نمونه: "+q.answer);let htmlFb='<div class="ans-line">'+(isOk?"✅ آفرین! درست بود.":"❌ اشتباه بود.")+" "+ansText+"</div>";if(q.explain)htmlFb+='<div class="exp-line">💡 '+q.explain+'</div>';feedback.innerHTML=htmlFb;renderMathIn(feedback);nextBtn.textContent=(currentIdx+1>=QUESTIONS.length)?"مشاهده نتیجه 🏁":"سوال بعدی ➡️";nextBtn.classList.remove("hidden");}}function nextQuestion(){{if(currentIdx+1>=QUESTIONS.length){{showResult();return;}}currentIdx++;renderQuestion();}}function showResult(){{document.getElementById("game-screen").classList.add("hidden");document.getElementById("result-screen").classList.remove("hidden");const total=QUESTIONS.length;const pct=total?Math.round((score/total)*100):0;document.getElementById("score-big").textContent=toFa(score)+" از "+toFa(total);document.getElementById("score-sub").textContent="درصد موفقیت: "+toFa(pct)+"٪";}}function restartGame(){{document.getElementById("result-screen").classList.add("hidden");document.getElementById("game-screen").classList.remove("hidden");startGame();}}window.addEventListener("DOMContentLoaded",function(){{if(window.renderMathInElement){{try{{renderMathInElement(document.body,{{delimiters:[{{left:"\\\\(",right:"\\\\)",display:false}}]}});}}catch(e){{}}}}}});</script></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f: f.write(html_content)
    return out_path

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
        W, H = A4; margin = 40
        self.setStrokeColor(COLOR_BORDER); self.setLineWidth(0.7); self.line(margin, 44, W - margin, 44)
        self.setStrokeColor(COLOR_GOLD); self.setLineWidth(1.8); self.line(W/2-30, 44, W/2+30, 44)
        self.setFont(MATH_FONT_BOLD, 8.5); self.setFillColor(COLOR_PRIMARY)
        self.drawCentredString(W/2, 29, fa(f"صفحه {self._pageNumber} از {page_count}"))
        self.setFont(MATH_FONT_REG, 8); self.setFillColor(COLOR_MUTED)
        if self.footer_subject: self.drawRightString(W-margin, 29, fa(self.footer_subject))
        self.drawString(margin, 29, fa("ربات هوشمند طراحی سوال"))

def draw_rounded_box(c, x, y, w, h, r=8, fill_color=None, stroke_color=None, line_width=1):
    c.saveState()
    if fill_color is not None: c.setFillColor(fill_color)
    if stroke_color is not None: c.setStrokeColor(stroke_color); c.setLineWidth(line_width)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke_color else 0, fill=1 if fill_color else 0)
    c.restoreState()

def draw_page_header(c, subject_label, grade_label, chapter_title):
    W, H = A4; margin = 40; banner_h = 68; banner_y = H - 32 - banner_h
    draw_rounded_box(c, margin+2, banner_y-3, W-2*margin, banner_h, r=14, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, margin, banner_y, W-2*margin, banner_h, r=14, fill_color=COLOR_PRIMARY)
    draw_rounded_box(c, W-margin-16, banner_y, 16, banner_h, r=10, fill_color=COLOR_GOLD)
    draw_rounded_box(c, margin, banner_y, 8, banner_h, r=6, fill_color=COLOR_GOLD)
    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 15.5)
    c.drawRightString(W-margin-28, banner_y+40, fa(f"دفترچه آزمون {subject_label}"))
    c.setFont(MATH_FONT_REG, 10.5); c.setFillColor(HexColor("#DBEAFE"))
    c.drawRightString(W-margin-28, banner_y+18, fa(f"{grade_label}  |  {chapter_title}"))
    c.setFont(MATH_FONT_BOLD, 9.5); c.setFillColor(COLOR_GOLD_LIGHT)
    c.drawString(margin+18, banner_y+28, fa("✦ طراحی هوشمند ✦"))
    return banner_y - 14

def draw_info_card(c, top_y, school_name="آموزشگاه"):
    W, H = A4; margin = 40; card_h = 58; y_card = top_y - card_h
    draw_rounded_box(c, margin+2, y_card-2, W-2*margin, card_h, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, margin, y_card, W-2*margin, card_h, r=10, fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.8)
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 10)
    c.drawRightString(W-margin-14, y_card+35, fa(f"نام آموزشگاه: {school_name}"))
    c.setFillColor(COLOR_TEXT); c.setFont(MATH_FONT_REG, 10)
    c.drawString(margin+14, y_card+35, fa("نام و نام خانوادگی: .............................."))
    c.setFont(MATH_FONT_REG, 9.5)
    c.drawRightString(W-margin-14, y_card+13, fa("تاریخ آزمون: ....... / ....... / ۱۴۰"))
    c.drawCentredString(W/2, y_card+13, fa("کلاس: ................"))
    c.drawString(margin+14, y_card+13, fa("نمره: .................."))
    return y_card - 18

TYPE_TAG_LABELS = {"mcq": "چهارگزینه‌ای", "tf": "صحیح / غلط", "blank": "جای خالی", "short": "پاسخ کوتاه"}

def draw_question_block(c, y, idx, q):
    W, H = A4; margin = 40; right_x = W - margin; left_x = margin; inner_w = W - 2 * margin
    qtype = q.get("type", "mcq"); q_text = q["q"]; options = q.get("options", [])
    q_lines = wrap_mixed_lines(q_text, MATH_FONT_BOLD, 10.8, inner_w - 82, c)
    q_line_heights = [line_height_for(l, 10.8) for l in q_lines]; q_block_h = sum(q_line_heights) + 14
    col_gap = 16; col_w = (inner_w - col_gap) / 2; text_max_w = col_w - 42
    opt_lines_list, opt_heights_list, two_col_mode = [], [], False
    if qtype in ("mcq", "tf"):
        opt_lines_list = [wrap_mixed_lines(opt, MATH_FONT_REG, 10, text_max_w, c) for opt in options]
        opt_heights_list = [[line_height_for(l, 10) for l in ol] for ol in opt_lines_list]
        two_col_mode = max(len(ol) for ol in opt_lines_list) <= 2
    if qtype in ("mcq", "tf"):
        if two_col_mode:
            rows = [(0, 1), (2, 3)] if len(options) == 4 else [(0, 1)]
            opt_area_h = sum(max(sum(opt_heights_list[a]), sum(opt_heights_list[b])) + 10 for a, b in rows) + 8
        else: opt_area_h = sum(sum(hs) + 10 for hs in opt_heights_list) + 8
    elif qtype == "blank": opt_area_h = 28
    else: opt_area_h = 48
    total_h = q_block_h + opt_area_h + 14
    if y - total_h < 65: c.showPage(); y = H - 55
    draw_rounded_box(c, left_x+2, y-total_h-2, inner_w, total_h, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, left_x, y-total_h, inner_w, total_h, r=10, fill_color=COLOR_WHITE, stroke_color=COLOR_BORDER, line_width=0.7)
    cx = right_x - 18; cy = y - 19
    c.setFillColor(COLOR_PRIMARY); c.circle(cx, cy, 11, stroke=0, fill=1)
    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 10.5); c.drawCentredString(cx, cy-3.5, fa(str(idx)))
    tag = TYPE_TAG_LABELS.get(qtype, "")
    if tag: c.setFont(MATH_FONT_REG, 7.8); c.setFillColor(COLOR_MUTED); c.drawRightString(right_x-36, cy+2, fa(f"({tag})"))
    ty = y - 12
    for line, lh in zip(q_lines, q_line_heights):
        draw_mixed_line(c, right_x-38, ty - lh/2, line, MATH_FONT_BOLD, 10.8); ty -= lh
    ty = y - q_block_h - 4
    if qtype in ("mcq", "tf") and options:
        if two_col_mode:
            bx_r = right_x - 6 - col_w; bx_l = left_x + 6
            rows = [(0, 1), (2, 3)] if len(options) == 4 else [(0, 1)]
            for row_opts in rows:
                row_h = max(sum(opt_heights_list[row_opts[0]]), sum(opt_heights_list[row_opts[1]])) + 10
                row_y = ty - row_h
                for col_i, opt_i in enumerate(row_opts):
                    bx = bx_r if col_i == 0 else bx_l
                    draw_rounded_box(c, bx, row_y, col_w, row_h-2, r=7, fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
                    badge_cx = bx + col_w - 17; badge_cy = row_y + (row_h-2)/2
                    c.setFillColor(COLOR_ACCENT); c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
                    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5)
                    c.drawCentredString(badge_cx, badge_cy-3.2, fa(OPTION_LETTERS[opt_i]))
                    lines = opt_lines_list[opt_i]; hs = opt_heights_list[opt_i]
                    cur_top = row_y + (row_h-2)/2 + sum(hs)/2; ly = cur_top
                    for line, lh in zip(lines, hs): draw_mixed_line(c, bx+col_w-32, ly-lh/2, line, MATH_FONT_REG, 10); ly -= lh
                ty -= row_h + 6
        else:
            for opt_i, lines in enumerate(opt_lines_list):
                hs = opt_heights_list[opt_i]; box_h = sum(hs) + 10
                bx = left_x + 6; bw = inner_w - 12; box_y = ty - box_h
                draw_rounded_box(c, bx, box_y, bw, box_h-2, r=7, fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
                badge_cx = bx + bw - 17; badge_cy = box_y + (box_h-2)/2
                c.setFillColor(COLOR_ACCENT); c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
                c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5)
                c.drawCentredString(badge_cx, badge_cy-3.2, fa(OPTION_LETTERS[opt_i]))
                cur_top = box_y + (box_h-2)/2 + sum(hs)/2; ly = cur_top
                for line, lh in zip(lines, hs): draw_mixed_line(c, bx+bw-32, ly-lh/2, line, MATH_FONT_REG, 10); ly -= lh
                ty -= box_h + 4
    elif qtype == "blank":
        bx = left_x + 8; bw = inner_w - 16; bh = 24
        draw_rounded_box(c, bx, ty-bh, bw, bh-2, r=6, fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9.5)
        c.drawRightString(right_x-18, ty-15, fa("پاسخ: .................................................."))
    else:
        bx = left_x + 8; bw = inner_w - 16; bh = 44
        draw_rounded_box(c, bx, ty-bh, bw, bh-2, r=6, fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.6)
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9.2)
        c.drawRightString(right_x-18, ty-14, fa("پاسخ خود را بنویسید:"))
        c.setStrokeColor(COLOR_BORDER); c.setLineWidth(0.5)
        c.line(left_x+18, ty-24, right_x-18, ty-24); c.line(left_x+18, ty-36, right_x-18, ty-36)
    return y - total_h - 12

def draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name="آموزشگاه"):
    W, H = A4; margin = 40; left_x, right_x, inner_w = margin, W - margin, W - 2 * margin
    c.showPage(); y = draw_page_header(c, f"{subject_label} - پاسخنامه", grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 12.5); c.drawRightString(right_x, y-10, fa("جدول کلید پاسخ‌ها"))
    c.setStrokeColor(COLOR_GOLD); c.setLineWidth(1.5); c.line(right_x-120, y-15, right_x, y-15); y -= 28
    cols, cell_gap, cell_h = 5, 8, 28; cell_w = (inner_w - (cols-1)*cell_gap)/cols
    quick_items = []
    for i, q in enumerate(questions):
        if q.get("type") in ("mcq", "tf"):
            val = OPTION_LETTERS[q["answer"]] if q["type"] == "mcq" else ("صحیح" if q["answer"] == 0 else "غلط")
            quick_items.append((i, val))
    if quick_items:
        for idx_quick, (qi, val) in enumerate(quick_items):
            col, row = idx_quick % cols, idx_quick // cols
            x = right_x - (col+1)*cell_w - col*cell_gap; cy = y - row*(cell_h+cell_gap) - cell_h
            draw_rounded_box(c, x, cy, cell_w, cell_h, r=6, fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.8)
            c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 8.2); c.drawRightString(x+cell_w-5, cy+9, fa(f"سوال {qi+1}"))
            c.setFillColor(COLOR_GREEN); c.setFont(MATH_FONT_BOLD, 10.5); c.drawCentredString(x+cell_w/2, cy+8, fa(val))
        y -= ((len(quick_items)+cols-1)//cols)*(cell_h+cell_gap) + 24
    if y < 130: c.showPage(); y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 12.5); c.drawRightString(right_x, y-10, fa("پاسخنامه تشریحی"))
    c.setStrokeColor(COLOR_GOLD); c.setLineWidth(1.5); c.line(right_x-120, y-15, right_x, y-15); y -= 30
    for i, q in enumerate(questions, 1):
        qtype = q.get("type", "mcq")
        q_lines = wrap_mixed_lines(q["q"], MATH_FONT_BOLD, 10.2, inner_w-54, c); q_hs = [line_height_for(l, 10.2) for l in q_lines]; q_h = sum(q_hs)
        if qtype == "mcq": ans_text = f"گزینه صحیح: {OPTION_LETTERS[q['answer']]}) {q['options'][q['answer']]}"
        elif qtype == "tf": ans_text = f"پاسخ صحیح: {'صحیح' if q['answer']==0 else 'غلط'}"
        elif qtype == "blank": ans_text = f"پاسخ: {q['answer']}"
        else: ans_text = f"پاسخ نمونه: {q['answer']}"
        ans_lines = wrap_mixed_lines(ans_text, MATH_FONT_BOLD, 9.8, inner_w-54, c); ans_hs = [line_height_for(l, 9.8) for l in ans_lines]; ans_h = sum(ans_hs)
        explain = q.get("explain", ""); exp_text = f"توضیح: {explain}" if explain else ""
        exp_lines = wrap_mixed_lines(exp_text, MATH_FONT_REG, 9.2, inner_w-54, c) if exp_text else []
        exp_hs = [line_height_for(l, 9.2) for l in exp_lines]; exp_h = sum(exp_hs)
        card_h = max(q_h+14, 34) + ans_h + 14 + (exp_h+10 if exp_lines else 0) + 14
        if y - card_h < 70: c.showPage(); y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10
        draw_rounded_box(c, left_x+2, y-card_h-2, inner_w, card_h, r=10, fill_color=COLOR_SHADOW)
        draw_rounded_box(c, left_x, y-card_h, inner_w, card_h, r=10, fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.7)
        cx = right_x-16; cy = y-17
        c.setFillColor(COLOR_PRIMARY); c.circle(cx, cy, 9.5, stroke=0, fill=1)
        c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5); c.drawCentredString(cx, cy-3.2, fa(str(i)))
        ty = y - 12
        for line, lh in zip(q_lines, q_hs): draw_mixed_line(c, right_x-34, ty-lh/2, line, MATH_FONT_BOLD, 10.2); ty -= lh
        ty -= 4
        ans_box_h = ans_h + 10
        draw_rounded_box(c, left_x+10, ty-ans_box_h, inner_w-20, ans_box_h, r=6, fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        ly = ty - 4
        for line, lh in zip(ans_lines, ans_hs): draw_mixed_line(c, right_x-18, ly-lh/2, line, MATH_FONT_BOLD, 9.8, color=COLOR_GREEN); ly -= lh
        ty -= ans_box_h + 6
        if exp_lines:
            c.setFillColor(COLOR_MUTED); ly = ty - 4
            for line, lh in zip(exp_lines, exp_hs): draw_mixed_line(c, right_x-18, ly-lh/2, line, MATH_FONT_REG, 9.2, color=COLOR_MUTED); ly -= lh
            ty = ly
        y -= card_h + 12

def create_quiz_pdf(out_path, grade_label, subject_label, chapter_title, questions, school_name="آموزشگاه", difficulty_label=""):
    register_fonts(); footer_txt = f"{subject_label} | {grade_label} | {chapter_title}"
    c = DesignedCanvas(out_path, pagesize=A4, footer_subject=footer_txt); W, H = A4
    y = H - 28; y = draw_page_header(c, subject_label, grade_label, chapter_title); y = draw_info_card(c, y, school_name)
    c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9)
    extra = f" | سطح: {difficulty_label}" if difficulty_label else ""
    c.drawRightString(W-40, y-4, fa(f"توجه: به همه سوال‌ها با دقت پاسخ دهید.{extra}")); y -= 22
    for i, q in enumerate(questions, 1): y = draw_question_block(c, y, i, q)
    draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name)
    c.save(); return out_path

def draw_worksheet_section_title(c, y, text):
    W, H = A4; margin = 40
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 12); c.drawRightString(W-margin, y, fa(text))
    c.setStrokeColor(COLOR_GOLD); c.setLineWidth(1.2); c.line(W-margin-110, y-4, W-margin, y-4)
    return y - 20

def draw_worksheet_exercise(c, y, idx, ex):
    W, H = A4; margin = 40; right_x = W - margin; left_x = margin; inner_w = W - 2*margin
    etype = str(ex.get("type", "problem")).lower()
    q_text = normalize_math_text(str(ex.get("q", "")))
    lines = wrap_mixed_lines(q_text, MATH_FONT_BOLD, 10.5, inner_w - 40, c) if q_text else []
    hs = [line_height_for(l, 10.5) for l in lines]
    needed = sum(hs) + 18
    if etype in ("problem", "short"): needed += 50
    elif etype == "draw": needed += 110
    elif etype == "match":
        left_items = ex.get("left", []); right_items = ex.get("right", [])
        needed += max(len(left_items), len(right_items)) * 20 + 10
    elif etype == "order":
        items = ex.get("items", []); needed += len(items) * 18 + 20
    elif etype == "truefalse": needed += 20
    else: needed += 26
    if y - needed < 65: c.showPage(); y = H - 55
    draw_rounded_box(c, left_x+2, y-needed-2, inner_w, needed, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, left_x, y-needed, inner_w, needed, r=10, fill_color=COLOR_WHITE, stroke_color=COLOR_BORDER, line_width=0.7)
    cx = right_x - 16; cy = y - 17
    c.setFillColor(COLOR_PRIMARY); c.circle(cx, cy, 10, stroke=0, fill=1)
    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5); c.drawCentredString(cx, cy-3.2, fa(str(idx)))
    ty = y - 12
    for line, lh in zip(lines, hs):
        draw_mixed_line(c, right_x-34, ty - lh/2, line, MATH_FONT_BOLD, 10.5); ty -= lh
    ty -= 6
    if etype == "blank":
        c.setStrokeColor(COLOR_BORDER); c.setLineWidth(0.6); c.line(left_x+20, ty-14, right_x-20, ty-14); ty -= 24
    elif etype in ("compute",):
        draw_rounded_box(c, left_x+10, ty-26, inner_w-20, 24, r=6, fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9); c.drawRightString(right_x-18, ty-17, fa("جواب: ....................")); ty -= 32
    elif etype in ("problem", "short"):
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9)
        c.drawRightString(right_x-18, ty-10, fa("حل:"))
        c.setStrokeColor(COLOR_BORDER); c.setLineWidth(0.5)
        for k in range(3): c.line(left_x+20, ty-22-k*16, right_x-20, ty-22-k*16)
        ty -= 66
    elif etype == "match":
        left_items = ex.get("left", []); right_items = ex.get("right", [])
        col_w = (inner_w - 40) / 2
        y_start = ty
        c.setFont(MATH_FONT_REG, 9.5); c.setFillColor(COLOR_TEXT)
        for i, it in enumerate(left_items):
            draw_mixed_line(c, right_x-20, y_start - i*18 - 8, wrap_mixed_lines(it, MATH_FONT_REG, 9.5, col_w-10, c)[0], MATH_FONT_REG, 9.5)
        for i, it in enumerate(right_items):
            draw_mixed_line(c, left_x+col_w+20, y_start - i*18 - 8, wrap_mixed_lines(it, MATH_FONT_REG, 9.5, col_w-10, c)[0], MATH_FONT_REG, 9.5)
        ty -= max(len(left_items), len(right_items))*18 + 10
    elif etype == "order":
        items = ex.get("items", [])
        for i, it in enumerate(items):
            c.setFillColor(COLOR_TEXT); c.setFont(MATH_FONT_REG, 9.5)
            c.drawRightString(right_x-24, ty - 12, fa(f"⬜ {it}")); ty -= 18
        ty -= 6
    elif etype == "draw":
        draw_rounded_box(c, left_x+20, ty-100, inner_w-40, 96, r=8, fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.8)
        ty -= 110
    elif etype == "truefalse":
        c.setFillColor(COLOR_TEXT); c.setFont(MATH_FONT_REG, 10)
        c.drawRightString(right_x-24, ty-12, fa("صحیح ☐     غلط ☐")); ty -= 20
    else:
        c.setStrokeColor(COLOR_BORDER); c.setLineWidth(0.6); c.line(left_x+20, ty-14, right_x-20, ty-14); ty -= 24
    return y - needed - 12

def create_worksheet_pdf(out_path, grade_label, subject_label, title, data, school_name="آموزشگاه", difficulty_label=""):
    register_fonts(); footer_txt = f"{subject_label} | {grade_label} | {title}"
    c = DesignedCanvas(out_path, pagesize=A4, footer_subject=footer_txt); W, H = A4
    y = H - 28
    # header
    margin = 40; banner_h = 68; banner_y = H - 32 - banner_h
    draw_rounded_box(c, margin+2, banner_y-3, W-2*margin, banner_h, r=14, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, margin, banner_y, W-2*margin, banner_h, r=14, fill_color=COLOR_PRIMARY)
    draw_rounded_box(c, W-margin-16, banner_y, 16, banner_h, r=10, fill_color=COLOR_GOLD)
    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 15.5)
    c.drawRightString(W-margin-28, banner_y+40, fa(f"کاربرگ تمرین {subject_label}"))
    c.setFont(MATH_FONT_REG, 10.5); c.setFillColor(HexColor("#DBEAFE"))
    c.drawRightString(W-margin-28, banner_y+18, fa(f"{grade_label}  |  {title}"))
    y = banner_y - 14
    y = draw_info_card(c, y, school_name)
    guide = data.get("guide", "").strip()
    if guide:
        y = draw_worksheet_section_title(c, y, "راهنمای کوتاه")
        glines = wrap_mixed_lines(guide, MATH_FONT_REG, 10, W-80, c)
        for line in glines:
            draw_mixed_line(c, W-40, y - line_height_for(line,10)/2, line, MATH_FONT_REG, 10); y -= line_height_for(line,10)
        y -= 8
    examples = data.get("examples", [])
    if examples:
        y = draw_worksheet_section_title(c, y, "مثال‌های حل‌شده")
        for ex in examples:
            q_lines = wrap_mixed_lines(ex.get("q",""), MATH_FONT_BOLD, 10, W-80, c)
            for line in q_lines:
                draw_mixed_line(c, W-40, y - line_height_for(line,10)/2, line, MATH_FONT_BOLD, 10); y -= line_height_for(line,10)
            a_lines = wrap_mixed_lines(ex.get("a",""), MATH_FONT_REG, 9.5, W-100, c)
            box_h = sum(line_height_for(l,9.5) for l in a_lines) + 12
            draw_rounded_box(c, 50, y - box_h, W-100, box_h, r=6, fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
            ly = y - 6
            for line in a_lines:
                draw_mixed_line(c, W-58, ly - line_height_for(line,9.5)/2, line, MATH_FONT_REG, 9.5, color=COLOR_GREEN); ly -= line_height_for(line,9.5)
            y -= box_h + 10
    exercises = data.get("exercises", [])
    if exercises:
        y = draw_worksheet_section_title(c, y, "تمرین‌ها")
        for i, ex in enumerate(exercises, 1):
            y = draw_worksheet_exercise(c, y, i, ex)
    c.save(); return out_path

def tg_math_text(text):
    s = normalize_math_text(text)
    def repl(m): return "\u2066" + to_fa_digits(m.group(0)) + "\u2069"
    s = MATH_TOKEN_PAT.sub(repl, s)
    return to_fa_digits(s)

# --- Menus ---
def build_mode_keyboard(subj_key, grade, ref, back_cb=None, section=None):
    modes = {
        "game": ("🎮 بازی تعاملی", "game"),
        "tg": ("📝 آزمون تعاملی در تلگرام", "tg"),
        "pdf": ("📄 نمونه سوال", "pdf"),
        "sum": ("📘 خلاصه", "sum"),
        "lesson": ("📚 طرح درس", "lesson"),
        "content": ("💡 محتوای آموزشی", "content"),
        "worksheet": ("📝 طراحی کاربرگ", "worksheet"),
    }
    section_modes = {
        "quiz": ("tg", "pdf"),
        "lesson": ("lesson",),
        "content": ("sum", "content"),
        "worksheet": ("worksheet",),
        "game": ("game",),
    }
    selected = section_modes.get(section, tuple(modes))
    rows = [[InlineKeyboardButton(modes[key][0], callback_data=f"mode:{modes[key][1]}:{subj_key}:{grade}:{ref}")]
            for key in selected]
    if back_cb:
        rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data=back_cb)])
    return InlineKeyboardMarkup(rows)

async def start(update, ctx):
    ctx.user_data.clear()
    await update.message.reply_text("🌟 به باما آزمون؛ دستیار آموزشی معلم ابتدایی خوش آمدید.\n\nاز منوی پایین، ابزار موردنیاز کلاس را انتخاب کنید:", reply_markup=main_menu_keyboard(update.effective_user.id))

async def menu_home(update, ctx):
    ctx.user_data.clear()
    await update.message.reply_text("🏠 منوی اصلی", reply_markup=main_menu_keyboard(update.effective_user.id))

async def menu_books(update, ctx):
    ctx.user_data.clear()
    kb = [
        [InlineKeyboardButton("پایه اول", callback_data="grade:1"), InlineKeyboardButton("پایه دوم", callback_data="grade:2"), InlineKeyboardButton("پایه سوم", callback_data="grade:3")],
        [InlineKeyboardButton("پایه چهارم", callback_data="grade:4"), InlineKeyboardButton("پایه پنجم", callback_data="grade:5"), InlineKeyboardButton("پایه ششم", callback_data="grade:6")],
    ]
    await update.message.reply_text("📚 پایه تحصیلی را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def menu_page(update, ctx):
    ctx.user_data.clear()
    kb = [
        [InlineKeyboardButton("پایه اول", callback_data="pgstart:1"), InlineKeyboardButton("پایه دوم", callback_data="pgstart:2"), InlineKeyboardButton("پایه سوم", callback_data="pgstart:3")],
        [InlineKeyboardButton("پایه چهارم", callback_data="pgstart:4"), InlineKeyboardButton("پایه پنجم", callback_data="pgstart:5"), InlineKeyboardButton("پایه ششم", callback_data="pgstart:6")],
    ]
    await update.message.reply_text("🔢 پایه کتاب را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def menu_help(update, ctx):
    ctx.user_data.clear()
    txt = "ℹ️ راهنمای دستیار معلم:\n• ابتدا یکی از ابزارهای منوی اصلی را انتخاب کنید.\n• پایه، درس و فصل را مشخص کنید تا خروجی متناسب با کتاب تولید شود.\n• طرح درس، محتوای آموزشی، کاربرگ، بازی و آزمون از مسیرهای جداگانه در دسترس‌اند.\n• ارزشیابی توصیفی فعال است؛ سطح پیشنهادی را معلم پیش از هرگونه ثبت نهایی بررسی و تأیید می‌کند.\n• برای انتخاب صفحه مشخص، گزینه محتوای صفحه خاص را بزنید."
    await update.message.reply_text(txt, reply_markup=main_menu_keyboard(update.effective_user.id))

async def on_home(update, ctx):
    q = update.callback_query
    await q.answer()
    ctx.user_data.clear()
    await q.delete_message()
    await ctx.bot.send_message(chat_id=q.message.chat_id, text="🏠 منوی اصلی دستیار معلم", reply_markup=main_menu_keyboard(q.from_user.id))

async def on_enter(update, ctx):
    q = update.callback_query; await q.answer()
    kb = [
        [InlineKeyboardButton("پایه اول", callback_data="grade:1"), InlineKeyboardButton("پایه دوم", callback_data="grade:2"), InlineKeyboardButton("پایه سوم", callback_data="grade:3")],
        [InlineKeyboardButton("پایه چهارم", callback_data="grade:4"), InlineKeyboardButton("پایه پنجم", callback_data="grade:5"), InlineKeyboardButton("پایه ششم", callback_data="grade:6")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="home")],
    ]
    await q.edit_message_text("پایه تحصیلی را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_grade(update, ctx):
    q = update.callback_query; await q.answer()
    grade = int(q.data.split(":")[1])
    subs = GRADE_SUBJECTS.get(grade, ["math", "farsi", "science"])
    kb = [[InlineKeyboardButton(SUBJECTS[s]["label"], callback_data=f"subj:{s}:{grade}")] for s in subs]
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="enter")])
    await q.edit_message_text(f"{GRADE_NAMES[grade]} انتخاب شد.\nدرس را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_subject(update, ctx):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str = q.data.split(":")
    grade = int(grade_str); subj_label = SUBJECTS[subj_key]["label"]
    if subj_key == "iq":
        topics = [
            ("patterns", "🔢 الگوهای عددی و تصویری"),
            ("logic", "🧠 منطق و استدلال"),
            ("spatial", "🧩 تجسم فضایی"),
            ("verbal", "🔤 هوش کلامی"),
            ("attention", "👀 دقت و تمرکز"),
        ]
        kb = [[InlineKeyboardButton(label, callback_data=f"iqtopic:{grade}:{key}")] for key, label in topics]
        kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")])
        await q.edit_message_text(f"🧠 حوزه هوش {GRADE_NAMES[grade]} را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))
        return
    await q.edit_message_text(f"در حال آماده‌سازی {subj_label} {GRADE_NAMES[grade]}... ⏳")
    book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
    if not book_id:
        await q.edit_message_text("کتاب در کش پیدا نشد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]])); return
    data = await asyncio.to_thread(get_book_data, book_id); chapters = data["chapters"]
    if not chapters:
        await q.edit_message_text("فصلی پیدا نشد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]])); return
    kb = [[InlineKeyboardButton(ch["title"], callback_data=f"ch:{subj_key}:{grade}:{i}")] for i, ch in enumerate(chapters)]
    if ctx.user_data.get("section") in (None, "quiz"):
        kb.append([InlineKeyboardButton("📚 آزمون از چند فصل", callback_data=f"mcstart:{subj_key}:{grade}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")])
    await q.edit_message_text(f"کتاب {subj_label} {GRADE_NAMES[grade]}\nفصل را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))
async def on_iq_topic(update, ctx):
    q = update.callback_query
    await q.answer()
    _, grade_str, topic_key = q.data.split(":")
    grade = int(grade_str)
    if topic_key not in IQ_TOPICS:
        await q.edit_message_text("حوزه انتخاب‌شده معتبر نیست.")
        return
    ref = f"iq:{topic_key}"
    kb = build_mode_keyboard("iq", grade, ref, back_cb=f"subj:iq:{grade}", section=ctx.user_data.get("section"))
    await q.edit_message_text(f"🧠 {IQ_TOPICS[topic_key]['title']}\nچه فعالیتی می‌خواهید آماده شود؟", reply_markup=kb)

async def on_chapter(update, ctx):
    q = update.callback_query
    await q.answer()
    _, subj_key, grade_str, idx_str = q.data.split(":")
    grade = int(grade_str)
    idx = int(idx_str)
    ref = f"c{idx}"
    kb = build_mode_keyboard(subj_key, grade, ref, back_cb=f"subj:{subj_key}:{grade}", section=ctx.user_data.get("section"))
    await q.edit_message_text("چه نوع محتوایی می‌خواهید؟", reply_markup=kb)
async def show_mode_keyboard_again(update, ctx):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str)
    kb = build_mode_keyboard(subj_key, grade, ref, section=ctx.user_data.get("section"))
    await q.edit_message_text("چه نوع محتوایی می‌خواهید؟", reply_markup=kb)

async def on_mode_choice(update, ctx):
    q = update.callback_query; await q.answer()
    parts = q.data.split(":")
    if len(parts) != 5: await q.edit_message_text("درخواست نامعتبر."); return
    _, mode, subj_key, grade_str, ref = parts; grade = int(grade_str)
    if mode == "sum":
        await q.edit_message_text("در حال آماده‌سازی خلاصه... ⏳")
        await send_summary_by_ref(update, ctx, grade, subj_key, ref); return
    if mode in ("lesson", "content"):
        label = "طرح درس" if mode == "lesson" else "محتوای آموزشی"
        await q.edit_message_text(f"در حال طراحی {label} متناسب با پایه و مبحث... ⏳")
        try:
            source = await asyncio.to_thread(get_ref_content, subj_key, grade, ref)
            data = await asyncio.to_thread(
                generate_teacher_material, mode, GRADE_NAMES[grade], SUBJECTS[subj_key]["label"],
                source["title"], source["text"], call_ai, parse_json_safe
            )
            safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", source["title"])[:35]
            html_out = f"cache/{mode}_{update.effective_chat.id}_{safe_name}.html"
            await asyncio.to_thread(
                create_teacher_material_html, html_out, mode, GRADE_NAMES[grade],
                SUBJECTS[subj_key]["label"], source["title"], data
            )
        except Exception as exc:
            print("Teacher material generation failed:", repr(exc)[:500])
            await q.edit_message_text(f"ساخت {label} کامل نشد: {str(exc)[:150]}\nلطفاً دوباره تلاش کنید.")
            return
        await q.edit_message_text(f"✅ {label} آماده شد.")
        with open(html_out, "rb") as file:
            await update.effective_chat.send_document(
                document=file, filename=f"{label}_{SUBJECTS[subj_key]['label']}.html",
                caption=f"📚 {label}\n{SUBJECTS[subj_key]['label']} | {GRADE_NAMES[grade]}\n📖 {source['title']}"
            )
        return
    if mode == "game":
        counts = [5]
        row = [InlineKeyboardButton("۵ مرحله ماجراجویی", callback_data=f"qn:{n}:mix:m:game:{subj_key}:{grade}:{ref}") for n in counts]
        kb = [row, [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mback:{subj_key}:{grade}:{ref}")]]
        await q.edit_message_text("🎮 بازی تعاملی\nتعداد مراحل بازی را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb)); return
    if mode == "worksheet":
        kb = [[InlineKeyboardButton("🟢 آسان", callback_data=f"diff:e:worksheet:{subj_key}:{grade}:{ref}"), InlineKeyboardButton("🟡 متوسط", callback_data=f"diff:m:worksheet:{subj_key}:{grade}:{ref}"), InlineKeyboardButton("🔴 دشوار", callback_data=f"diff:h:worksheet:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mback:{subj_key}:{grade}:{ref}")]]
        await q.edit_message_text("📝 طراحی کاربرگ\nسطح را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton("🟢 آسان", callback_data=f"diff:e:{mode}:{subj_key}:{grade}:{ref}"), InlineKeyboardButton("🟡 متوسط", callback_data=f"diff:m:{mode}:{subj_key}:{grade}:{ref}"), InlineKeyboardButton("🔴 دشوار", callback_data=f"diff:h:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mback:{subj_key}:{grade}:{ref}")]]
    await q.edit_message_text(f"{MODE_LABELS.get(mode, mode)}\nسطح را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_difficulty_choice(update, ctx):
    q = update.callback_query; await q.answer()
    _, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str)
    if mode == "worksheet":
        counts = [5, 8, 10]
        row = [InlineKeyboardButton(f"{to_fa_digits(n)} تمرین", callback_data=f"qn:{n}:ws:{diff}:worksheet:{subj_key}:{grade}:{ref}") for n in counts]
        kb = [row, [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mode:worksheet:{subj_key}:{grade}:{ref}")]]
        await q.edit_message_text(f"سطح: {DIFF_LABELS.get(diff, diff)}\nتعداد تمرین را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb)); return
    # tg/pdf
    kb = [[InlineKeyboardButton("تستی (چهارگزینه‌ای)", callback_data=f"qt:mcq:{diff}:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("صحیح / غلط", callback_data=f"qt:tf:{diff}:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("جای خالی", callback_data=f"qt:blank:{diff}:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("پاسخ کوتاه", callback_data=f"qt:short:{diff}:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("🧩 ترکیبی", callback_data=f"qt:mix:{diff}:{mode}:{subj_key}:{grade}:{ref}")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mode:{mode}:{subj_key}:{grade}:{ref}")]]
    await q.edit_message_text(f"سطح: {DIFF_LABELS.get(diff, diff)}\nنوع سوال را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_qtype_choice(update, ctx):
    q = update.callback_query; await q.answer()
    _, qt, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str); counts = [5, 10, 15]
    row = [InlineKeyboardButton(f"{to_fa_digits(n)} سوال", callback_data=f"qn:{n}:{qt}:{diff}:{mode}:{subj_key}:{grade}:{ref}") for n in counts]
    kb = [row, [InlineKeyboardButton("🔙 بازگشت", callback_data=f"mode:{mode}:{subj_key}:{grade}:{ref}")]]
    await q.edit_message_text(f"نوع: {QTYPE_LABELS.get(qt, qt)}\nتعداد را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_qnum_final(update, ctx):
    q = update.callback_query; await q.answer()
    _, n_str, qt, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    n = int(n_str); grade = int(grade_str); subj_label = SUBJECTS[subj_key]["label"]; diff_text = DIFF_LABELS.get(diff, "متوسط")
    await q.edit_message_text(f"در حال ساخت {to_fa_digits(n)} مورد ({QTYPE_LABELS.get(qt, qt)} — {diff_text})... ⏳")
    try:
        content = await asyncio.to_thread(get_ref_content, subj_key, grade, ref)
    except Exception as e:
        await q.edit_message_text(f"خطا: {str(e)[:120]}"); return
    if mode == "worksheet":
        try:
            data = await asyncio.to_thread(generate_worksheet_data, grade, subj_label, content["title"], content["text"], n, diff)
        except Exception as e:
            await q.edit_message_text(f"خطا در تولید کاربرگ: {str(e)[:120]}"); return
        await q.edit_message_text("در حال ساخت PDF کاربرگ... ⏳")
        try:
            pdf_out = f"cache/worksheet_{update.effective_chat.id}.pdf"
            await asyncio.to_thread(create_worksheet_pdf, pdf_out, GRADE_NAMES[grade], subj_label, content["title"], data, RUNTIME_SETTINGS["school_name"], diff_text)
        except Exception as e:
            await q.edit_message_text(f"خطا در ساخت PDF کاربرگ: {e}"); return
        await q.edit_message_text("✅ کاربرگ آماده شد.")
        with open(pdf_out, "rb") as f:
            await update.effective_chat.send_document(document=f, filename=f"کاربرگ_{GRADE_NAMES[grade]}_{subj_label}.pdf", caption=f"📝 کاربرگ {subj_label} - {GRADE_NAMES[grade]}\n📖 {content['title']}\nسطح: {diff_text}")
        return
    if mode == "game":
        await q.edit_message_text("در حال طراحی ماجراجویی آموزشی و مأموریت‌های تعاملی... ⏳")
        try:
            game_data = await asyncio.to_thread(
                generate_game_package, GRADE_NAMES[grade], subj_label, content["title"],
                content["text"], call_ai, parse_json_safe
            )
            safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", content["title"])[:35]
            html_out = f"cache/adventure_{update.effective_chat.id}_{safe_name}.html"
            await asyncio.to_thread(
                create_adventure_game_html, html_out, GRADE_NAMES[grade],
                subj_label, content["title"], game_data
            )
        except Exception as e:
            print("Adventure game generation failed:", repr(e)[:500])
            await q.edit_message_text(f"ساخت بازی کامل نشد: {str(e)[:150]}\nلطفاً دوباره تلاش کنید.")
            return
        await q.edit_message_text("بازی ماجراجویی آماده شد! 🏆")
        with open(html_out, "rb") as f:
            await update.effective_chat.send_document(
                document=f, filename=f"بازی_ماجراجویی_{subj_label}.html",
                caption=f"🎮 {game_data['story_title']}\n📚 {subj_label} | {GRADE_NAMES[grade]}\n🗺️ ۵ مأموریت تعاملی"
            )
        return
    if qt == "ws": qt = "mix"
    try:
        questions = await asyncio.to_thread(generate_questions_mixed, grade, subj_label, content["title"], content["text"], n, diff, qt)
    except Exception as e:
        await q.edit_message_text(f"خطا در تولید سوال: {str(e)[:120]}"); return
    if not questions:
        await q.edit_message_text("سوالی تولید نشد."); return
    if mode == "pdf":
        await q.edit_message_text("در حال ساخت PDF... ⏳")
        try:
            pdf_out = f"cache/quiz_{update.effective_chat.id}.pdf"
            await asyncio.to_thread(create_quiz_pdf, pdf_out, GRADE_NAMES[grade], subj_label, content["title"], questions, RUNTIME_SETTINGS["school_name"], diff_text)
        except Exception as e:
            await q.edit_message_text(f"خطا در ساخت PDF: {e}"); return
        await q.edit_message_text("✅ نمونه سوال آماده شد.")
        with open(pdf_out, "rb") as f:
            await update.effective_chat.send_document(document=f, filename=f"نمونه_سوال_{GRADE_NAMES[grade]}_{subj_label}.pdf", caption=f"📄 {subj_label} - {GRADE_NAMES[grade]}\n📖 {content['title']}\n{diff_text}")
    elif mode == "game":
        await q.edit_message_text("در حال ساخت بازی تعاملی... ⏳")
        try:
            safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", content["title"])[:35]
            html_out = f"cache/game_{update.effective_chat.id}_{safe_name}.html"
            await asyncio.to_thread(create_game_html, html_out, GRADE_NAMES[grade], subj_label, content["title"], questions)
        except Exception as e:
            await q.edit_message_text(f"خطا در ساخت بازی: {e}"); return
        await q.edit_message_text("✅ بازی تعاملی آماده شد.")
        with open(html_out, "rb") as f:
            await update.effective_chat.send_document(document=f, filename=f"بازی_{subj_label}.html", caption=f"🎮 بازی تعاملی {subj_label} - {GRADE_NAMES[grade]}\n📖 {content['title']}\n{to_fa_digits(len(questions))} سوال")
    else:
        ctx.user_data["iq"] = {"qs": questions, "idx": 0, "score": 0, "title": content["title"], "subj_key": subj_key, "grade": grade, "diff": diff}
        await q.edit_message_text("✅ آماده شد! آزمون شروع می‌شود...")
        await send_iq_question(update, ctx)

# Interactive TG handlers
def build_iq_question_kb(questions, q_idx):
    q = questions[q_idx]; qtype = q.get("type", "mcq")
    if qtype == "mcq":
        labels = [(o[:22] + "…") if len(o) > 23 else o for o in q["options"]]
        return InlineKeyboardMarkup([[InlineKeyboardButton(f"الف) {labels[0]}", callback_data=f"ans:{q_idx}:0"), InlineKeyboardButton(f"ب) {labels[1]}", callback_data=f"ans:{q_idx}:1")], [InlineKeyboardButton(f"ج) {labels[2]}", callback_data=f"ans:{q_idx}:2"), InlineKeyboardButton(f"د) {labels[3]}", callback_data=f"ans:{q_idx}:3")]])
    if qtype == "tf": return InlineKeyboardMarkup([[InlineKeyboardButton("✅ صحیح", callback_data=f"ans:{q_idx}:0"), InlineKeyboardButton("❌ غلط", callback_data=f"ans:{q_idx}:1")]])
    return InlineKeyboardMarkup([[InlineKeyboardButton("💡 مشاهده پاسخ و خودارزیابی", callback_data=f"rev:{q_idx}")]])

async def send_iq_question(update, ctx):
    sess = ctx.user_data.get("iq")
    if not sess: return
    idx, qs = sess["idx"], sess["qs"]
    if idx >= len(qs):
        await update.effective_chat.send_message(f"🎉 پایان آزمون!\nامتیاز: {to_fa_digits(sess['score'])} از {to_fa_digits(len(qs))}")
        ctx.user_data.pop("iq", None); ctx.user_data.pop("awaiting_tg_answer", None); return
    q = qs[idx]; qtype = q.get("type", "mcq"); type_tag = TYPE_TAG_LABELS.get(qtype, "")
    txt = f"❓ سوال {to_fa_digits(idx+1)} از {to_fa_digits(len(qs))} ({type_tag})\n\n{tg_math_text(q['q'])}"
    if qtype in ("blank", "short"):
        txt += "\n\n✍️ پاسخ را بنویسید یا دکمه را بزنید."
        ctx.user_data["awaiting_tg_answer"] = {"q_idx": idx}
    else:
        ctx.user_data.pop("awaiting_tg_answer", None)
    kb = build_iq_question_kb(qs, idx)
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.effective_chat.send_message(txt, reply_markup=kb)

def norm_answer_text(s):
    s = to_ascii_digits(str(s or "")).lower().replace("ي","ی").replace("ك","ک")
    return re.sub(r"[\s\u200c،,.;؛!؟?\"'()\[\]{}]+", "", s)

async def on_iq_answer(update, ctx):
    q = update.callback_query; await q.answer()
    _, q_idx_str, opt_str = q.data.split(":"); q_idx, opt = int(q_idx_str), int(opt_str)
    sess = ctx.user_data.get("iq")
    if not sess: await q.edit_message_text("منقضی شده."); return
    qs = sess["qs"]
    if q_idx >= len(qs): return
    item = qs[q_idx]; correct = item["answer"]
    if item["type"] == "tf":
        chosen_txt = "صحیح" if opt == 0 else "غلط"; correct_txt = "صحیح" if correct == 0 else "غلط"
    else:
        chosen_txt = item["options"][opt]; correct_txt = item["options"][correct]
    if opt == correct: sess["score"] += 1; res = "✅ آفرین! درست بود."
    else: res = f"❌ اشتباه. جواب درست: {tg_math_text(correct_txt)}"
    txt = f"سوال {to_fa_digits(q_idx+1)}: {tg_math_text(item['q'])}\n\nانتخاب شما: {tg_math_text(chosen_txt)}\n\n{res}"
    if item.get("explain"): txt += f"\n💡 {tg_math_text(item['explain'])}"
    await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{q_idx+1}")]]))

async def on_iq_reveal(update, ctx):
    q = update.callback_query; await q.answer()
    _, q_idx_str = q.data.split(":"); q_idx = int(q_idx_str)
    sess = ctx.user_data.get("iq")
    if not sess: await q.edit_message_text("منقضی شده."); return
    item = sess["qs"][q_idx]
    txt = f"سوال {to_fa_digits(q_idx+1)}: {tg_math_text(item['q'])}\n\n✅ پاسخ نمونه: {tg_math_text(item['answer'])}"
    if item.get("explain"): txt += f"\n💡 {tg_math_text(item['explain'])}"
    txt += "\n\nآیا درست بود؟"
    await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ درست", callback_data=f"self:{q_idx}:1"), InlineKeyboardButton("❌ غلط", callback_data=f"self:{q_idx}:0")]]))

async def on_iq_self(update, ctx):
    q = update.callback_query; await q.answer()
    _, q_idx_str, ok_str = q.data.split(":"); q_idx = int(q_idx_str); ok = ok_str == "1"
    sess = ctx.user_data.get("iq")
    if not sess: await q.edit_message_text("منقضی شده."); return
    if ok: sess["score"] += 1
    await q.edit_message_text("ثبت شد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{q_idx+1}")]]))

async def on_iq_next(update, ctx):
    q = update.callback_query; await q.answer()
    _, next_idx_str = q.data.split(":"); next_idx = int(next_idx_str)
    sess = ctx.user_data.get("iq")
    if not sess: await q.edit_message_text("منقضی شده."); return
    sess["idx"] = next_idx; await send_iq_question(update, ctx)

# Summary
async def send_summary_by_ref(update, ctx, grade, subj_key, ref):
    try: content = await asyncio.to_thread(get_ref_content, subj_key, grade, ref)
    except Exception as e: await update.effective_chat.send_message(f"خطا: {str(e)[:120]}"); return
    title, text = content["title"], content["text"]
    await update.effective_chat.send_message("در حال آماده‌سازی خلاصه... ⏳")
    try: data = await asyncio.to_thread(generate_summary_data, grade, SUBJECTS[subj_key]["label"], title, text)
    except Exception as e: await update.effective_chat.send_message(f"خطا: {str(e)[:120]}"); return
    if data.get("summary"): await update.effective_chat.send_message(f"📝 خلاصه «{title}»:\n\n{tg_math_text(data['summary'])[:3500]}")
    safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", title)[:40]
    html_out = f"cache/summary_{update.effective_chat.id}_{safe_name}.html"
    try: await asyncio.to_thread(create_summary_html, html_out, GRADE_NAMES[grade], SUBJECTS[subj_key]["label"], title, data)
    except Exception as e: await update.effective_chat.send_message(f"خطا: {str(e)[:120]}"); return
    with open(html_out, "rb") as f:
        await update.effective_chat.send_document(document=f, filename=f"خلاصه_{SUBJECTS[subj_key]['label']}.html", caption=f"📘 {SUBJECTS[subj_key]['label']} - {GRADE_NAMES[grade]}\n📖 {title}")

# Page specific
async def on_pgstart(update, ctx):
    q = update.callback_query; await q.answer()
    grade = int(q.data.split(":")[1]); subs = [s for s in GRADE_SUBJECTS.get(grade, ["math","farsi","science"]) if s != "iq"]
    kb = [[InlineKeyboardButton(SUBJECTS[s]["label"], callback_data=f"pgsubj:{s}:{grade}")] for s in subs]
    await q.edit_message_text(f"{GRADE_NAMES[grade]} انتخاب شد.\nدرس را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def on_pgsubj(update, ctx):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str = q.data.split(":"); grade = int(grade_str)
    ctx.user_data["awaiting_page"] = {"subj_key": subj_key, "grade": grade}
    await q.edit_message_text("🔢 شماره صفحه را بفرستید (مثلاً 25).\nبرای لغو منوی اصلی را بزنید.")

async def on_page_text(update, ctx):
    info = ctx.user_data["awaiting_page"]; txt = to_ascii_digits(update.message.text.strip())
    if not txt.isdigit(): await update.message.reply_text("لطفاً فقط شماره صفحه را بفرستید."); return
    page_num = int(txt); subj_key, grade = info["subj_key"], info["grade"]
    ctx.user_data["awaiting_page"] = None
    book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
    if not book_id: await update.message.reply_text("کتاب پیدا نشد."); return
    data = await asyncio.to_thread(get_book_data, book_id); pages = data.get("pages", [])
    if not pages: await update.message.reply_text("اطلاعات صفحه‌ها در کش نیست."); return
    if page_num < 1 or page_num > len(pages): await update.message.reply_text(f"شماره صفحه باید بین ۱ و {len(pages)} باشد."); return
    if len(pages[page_num-1]) < 60: await update.message.reply_text("این صفحه متن کافی ندارد."); return
    ref = f"p{page_num}"
    kb = build_mode_keyboard(subj_key, grade, ref)
    await update.message.reply_text(f"صفحه {to_fa_digits(page_num)} انتخاب شد. چه محتوایی بسازیم؟", reply_markup=kb)

# Multi-chapter selection
def mc_keyboard(subj_key, grade, selected, chapters):
    rows = []
    for i, ch in enumerate(chapters):
        mark = "✅" if i in selected else "⬜️"
        rows.append([InlineKeyboardButton(f"{mark} {ch['title'][:40]}", callback_data=f"mct:{i}")])
    rows.append([InlineKeyboardButton("✅ تأیید", callback_data="mcdone"), InlineKeyboardButton("همه", callback_data="mcall"), InlineKeyboardButton("پاک", callback_data="mcclr")])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data=f"subj:{subj_key}:{grade}")])
    return InlineKeyboardMarkup(rows)

async def on_mc_start(update, ctx):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str = q.data.split(":"); grade = int(grade_str)
    book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
    if not book_id: await q.edit_message_text("کتاب پیدا نشد."); return
    data = await asyncio.to_thread(get_book_data, book_id); chapters = data.get("chapters", [])
    ctx.user_data["mc"] = {"subj_key": subj_key, "grade": grade, "selected": set(), "chapters": chapters}
    await q.edit_message_text("📚 فصل‌هایی که می‌خواهید انتخاب کنید:", reply_markup=mc_keyboard(subj_key, grade, set(), chapters))

async def on_mc_toggle(update, ctx):
    q = update.callback_query; await q.answer()
    idx = int(q.data.split(":")[1]); mc = ctx.user_data.get("mc")
    if not mc: return
    if idx in mc["selected"]: mc["selected"].remove(idx)
    else: mc["selected"].add(idx)
    await q.edit_message_text("📚 فصل‌ها را انتخاب کنید:", reply_markup=mc_keyboard(mc["subj_key"], mc["grade"], mc["selected"], mc["chapters"]))

async def on_mc_all(update, ctx):
    q = update.callback_query; await q.answer(); mc = ctx.user_data.get("mc")
    if not mc: return
    mc["selected"] = set(range(len(mc["chapters"])))
    await q.edit_message_text("📚 همه فصل‌ها انتخاب شدند:", reply_markup=mc_keyboard(mc["subj_key"], mc["grade"], mc["selected"], mc["chapters"]))

async def on_mc_clear(update, ctx):
    q = update.callback_query; await q.answer(); mc = ctx.user_data.get("mc")
    if not mc: return
    mc["selected"].clear()
    await q.edit_message_text("📚 انتخاب‌ها پاک شد:", reply_markup=mc_keyboard(mc["subj_key"], mc["grade"], mc["selected"], mc["chapters"]))

async def on_mc_done(update, ctx):
    q = update.callback_query
    await q.answer()
    mc = ctx.user_data.get("mc")
    if not mc:
        return
    if not mc["selected"]:
        await q.answer("حداقل یک فصل انتخاب کنید.", show_alert=True)
        return
    indices = sorted(mc["selected"])
    ref = "mc" + ",".join(str(i) for i in indices)
    kb = build_mode_keyboard(
        mc["subj_key"], mc["grade"], ref,
        back_cb=f"subj:{mc['subj_key']}:{mc['grade']}",
        section=ctx.user_data.get("section")
    )
    await q.edit_message_text(
        f"فصل‌های انتخاب‌شده: {len(indices)}\nچه محتوایی بسازیم؟",
        reply_markup=kb
    )
# Persistent repository-level settings (GitHub Actions repository variables)
def load_runtime_settings():
    if not GH_TOKEN:
        print("GH_TOKEN/GITHUB_TOKEN is unavailable; using default runtime settings.")
        return
    try:
        url = f"https://api.github.com/repos/{GH_REPO}/actions/variables/SCHOOL_NAME"
        response = requests.get(url, headers={"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}, timeout=15)
        if response.status_code == 200:
            value = str(response.json().get("value", "")).strip()
            if value: RUNTIME_SETTINGS["school_name"] = value[:60]
        elif response.status_code != 404:
            print("Could not load SCHOOL_NAME repository variable:", response.status_code, response.text[:200])
    except Exception as exc:
        print("Could not load persistent settings:", repr(exc)[:200])

def save_school_name(value):
    if not GH_TOKEN: return False, "توکن دسترسی پایدار تنظیم نشده است."
    url = f"https://api.github.com/repos/{GH_REPO}/actions/variables/SCHOOL_NAME"
    headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    try:
        check = requests.get(url, headers=headers, timeout=15)
        if check.status_code == 200:
            response = requests.patch(url, headers=headers, json={"name": "SCHOOL_NAME", "value": value}, timeout=15)
        elif check.status_code == 404:
            response = requests.post(f"https://api.github.com/repos/{GH_REPO}/actions/variables", headers=headers, json={"name": "SCHOOL_NAME", "value": value}, timeout=15)
        else:
            return False, f"بررسی تنظیمات ناموفق بود (HTTP {check.status_code})."
        if response.status_code in (201, 204):
            RUNTIME_SETTINGS["school_name"] = value
            return True, "نام آموزشگاه ذخیره شد."
        return False, f"ذخیره تنظیمات ناموفق بود (HTTP {response.status_code})."
    except Exception as exc:
        return False, f"خطا در ذخیره تنظیمات: {str(exc)[:120]}"

# Admin
async def admin_cmd(update, ctx):
    if not is_admin(update.effective_user.id): await update.message.reply_text("⛔ فقط مدیر."); return
    kb = [[InlineKeyboardButton("📊 وضعیت", callback_data="admin_status")], [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")], [InlineKeyboardButton("🔄 به‌روزرسانی کش", callback_data="admin_cache")]]
    await update.message.reply_text("🛠 پنل مدیریت", reply_markup=InlineKeyboardMarkup(kb))

async def admin_panel_cb(update, ctx):
    q = update.callback_query; await q.answer()
    if not is_admin(q.from_user.id): await q.edit_message_text("⛔ دسترسی ندارید."); return
    kb_back = [[InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")]]
    if q.data == "admin_panel":
        kb = [[InlineKeyboardButton("📊 وضعیت", callback_data="admin_status")], [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")], [InlineKeyboardButton("🔄 به‌روزرسانی کش", callback_data="admin_cache")]]
        await q.edit_message_text("🛠 پنل مدیریت", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data == "admin_status":
        books, chapters = load_books_index(), load_precomputed_chapters()
        await q.edit_message_text(f"📊 وضعیت:\nکتاب‌ها: {len(books)}\nفصل‌ها: {len(chapters)}\nآموزشگاه: {RUNTIME_SETTINGS['school_name']}\nGroq: {'فعال ✅' if GROQ_KEY else 'غیرفعال ❌'}", reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_school":
        ctx.user_data["awaiting_school"] = True; await q.edit_message_text("نام جدید آموزشگاه:", reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_cache":
        if not GH_TOKEN: await q.edit_message_text("GH_TOKEN تنظیم نشده.", reply_markup=InlineKeyboardMarkup(kb_back)); return
        ok, msg = await asyncio.to_thread(trigger_github_cache_workflow)
        await q.edit_message_text(("✅ " if ok else "❌ ") + msg, reply_markup=InlineKeyboardMarkup(kb_back))

def trigger_github_cache_workflow():
    try:
        url = f"https://api.github.com/repos/{GH_REPO}/actions/workflows/build_cache.yml/dispatches"
        r = requests.post(url, headers={"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}, json={"ref": "main"}, timeout=30)
        return (True, "درخواست ارسال شد.") if r.status_code == 204 else (False, f"خطا ({r.status_code})")
    except Exception as e: return False, f"خطا: {e}"


# Teacher document intake (PDF/DOCX/images)
async def process_teacher_upload(message, ctx, file_id, filename, file_size=None):
    suffix = os.path.splitext(filename.lower())[1]
    supported = (".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp")
    if suffix not in supported:
        await message.reply_text("فرمت پشتیبانی نمی‌شود؛ PDF، DOCX، PNG، JPG یا WEBP ارسال کنید.")
        return
    try:
        validate_upload_size(0, file_size)
    except DocumentIntakeError as exc:
        await message.reply_text(str(exc))
        return

    await message.reply_text("فایل دریافت شد؛ در حال استخراج متن... ⏳")
    try:
        telegram_file = await ctx.bot.get_file(file_id)
        payload = bytes(await telegram_file.download_as_bytearray())
        validate_upload_size(len(payload), file_size)
        extracted = await asyncio.to_thread(extract_document_text, filename, payload)
    except DocumentIntakeError as exc:
        await message.reply_text(str(exc))
        return
    except Exception as exc:
        print("Teacher upload failed:", repr(exc)[:400])
        await message.reply_text("دریافت یا خواندن فایل با مشکل روبه‌رو شد. لطفاً دوباره تلاش کنید.")
        return

    upload_id = str(time.time_ns())
    ctx.user_data["document_source"] = {
        "upload_id": upload_id,
        "uploaded_at": time.time(),
        "filename": filename[:120],
        "text": extracted["text"],
        "format": extracted["format"],
        "pages": extracted["pages"],
        "ocr_pages": extracted.get("ocr_pages", 0),
    }
    ctx.user_data.pop("awaiting_doc_details", None)
    ctx.user_data.pop("awaiting_doc_upload_id", None)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 طرح درس", callback_data=f"docact:lesson:{upload_id}"),
         InlineKeyboardButton("💡 محتوای آموزشی", callback_data=f"docact:content:{upload_id}")],
        [InlineKeyboardButton("📝 طراحی نمونه سؤال", callback_data=f"docact:quiz:{upload_id}"),
         InlineKeyboardButton("🧩 طراحی کاربرگ", callback_data=f"docact:worksheet:{upload_id}")],
        [InlineKeyboardButton("لغو", callback_data=f"docact:cancel:{upload_id}")],
    ])
    ocr_pages = extracted.get("ocr_pages", 0)
    ocr_note = (
        f"\\nصفحات/تصاویر خوانده‌شده با OCR فارسی: {to_fa_digits(ocr_pages)}"
        if ocr_pages else ""
    )
    await message.reply_text(
        f"متن فایل با موفقیت استخراج شد.\\n"
        f"صفحات: {to_fa_digits(extracted['pages'])} | حجم متن: {to_fa_digits(len(extracted['text']))} نویسه"
        f"{ocr_note}\\n\\n"
        "از این متن برای چه کاری استفاده کنیم؟",
        reply_markup=kb
    )


async def on_document_upload(update, ctx):
    message = update.message
    doc = message.document if message else None
    if not doc:
        return
    filename = (doc.file_name or "upload").strip()
    await process_teacher_upload(message, ctx, doc.file_id, filename, doc.file_size)


async def on_photo_upload(update, ctx):
    message = update.message
    photos = message.photo if message else None
    if not photos:
        return
    photo = photos[-1]
    filename = f"telegram_photo_{message.message_id}.jpg"
    await process_teacher_upload(message, ctx, photo.file_id, filename, photo.file_size)


async def on_document_action(update, ctx):
    q = update.callback_query
    await q.answer()
    parts = q.data.split(":", 2)
    action = parts[1] if len(parts) > 1 else ""
    upload_id = parts[2] if len(parts) > 2 else ""
    source = ctx.user_data.get("document_source")
    if not source or upload_id != source.get("upload_id"):
        await q.edit_message_text("این دکمه مربوط به فایل قبلی است یا نشست آن منقضی شده؛ لطفاً فایل را دوباره ارسال کنید.")
        return
    if is_upload_session_expired(source.get("uploaded_at")):
        ctx.user_data.pop("document_source", None)
        ctx.user_data.pop("awaiting_doc_details", None)
        ctx.user_data.pop("awaiting_doc_upload_id", None)
        await q.edit_message_text("مهلت استفاده از فایل تمام شده است؛ لطفاً فایل را دوباره ارسال کنید.")
        return
    if action == "cancel":
        ctx.user_data.pop("document_source", None)
        ctx.user_data.pop("awaiting_doc_details", None)
        ctx.user_data.pop("awaiting_doc_upload_id", None)
        await q.edit_message_text("فرآیند استفاده از فایل لغو شد.")
        return
    if action not in ("lesson", "content", "quiz", "worksheet"):
        await q.edit_message_text("درخواست نامعتبر است.")
        return
    ctx.user_data["awaiting_doc_details"] = action
    ctx.user_data["awaiting_doc_upload_id"] = upload_id
    await q.edit_message_text(
        "لطفاً پایه، درس و مبحث را با این قالب بفرستید:\n"
        "پایه سوم | علوم | فصل آب\n\n"
        "فقط اطلاعات آموزشی را ارسال کنید و نام یا مشخصات دانش‌آموزان را ننویسید."
    )

async def process_document_request(update, ctx, details_text):
    action = ctx.user_data.get("awaiting_doc_details")
    source = ctx.user_data.get("document_source")
    expected_upload_id = ctx.user_data.get("awaiting_doc_upload_id")
    if not action or not source or expected_upload_id != source.get("upload_id"):
        ctx.user_data.pop("awaiting_doc_details", None)
        ctx.user_data.pop("awaiting_doc_upload_id", None)
        await update.message.reply_text("اطلاعات فایل در دسترس نیست یا فایل جدیدی جایگزین شده است؛ لطفاً دوباره فایل را انتخاب کنید.")
        return
    if is_upload_session_expired(source.get("uploaded_at")):
        ctx.user_data.pop("document_source", None)
        ctx.user_data.pop("awaiting_doc_details", None)
        ctx.user_data.pop("awaiting_doc_upload_id", None)
        await update.message.reply_text("مهلت استفاده از فایل تمام شده است؛ لطفاً فایل را دوباره ارسال کنید.")
        return
    parts = [part.strip() for part in details_text.split("|", 2)]
    if len(parts) != 3 or not all(parts):
        await update.message.reply_text("قالب اطلاعات کامل نیست. نمونه: پایه سوم | علوم | فصل آب")
        return
    grade_label, subject_label, topic = parts
    grade_match = re.search(r"([1-6])", to_ascii_digits(grade_label))
    if not grade_match:
        grade_match = re.search(r"(اول|دوم|سوم|چهارم|پنجم|ششم)", grade_label)
        grade_words = {"اول": 1, "دوم": 2, "سوم": 3, "چهارم": 4, "پنجم": 5, "ششم": 6}
        grade = grade_words.get(grade_match.group(1), 0) if grade_match else 0
    else:
        grade = int(grade_match.group(1))
    if grade not in GRADE_NAMES:
        await update.message.reply_text("پایه باید از اول تا ششم دبستان باشد.")
        return
    subject_key = next((key for key, value in SUBJECTS.items()
                        if value["label"] == subject_label or key == subject_label.lower()), None)
    if not subject_key:
        aliases = {"اجتماعی": "social", "مطالعات اجتماعی": "social", "هوش": "iq",
                   "استعداد تحلیلی": "iq", "علوم تجربی": "science"}
        subject_key = aliases.get(subject_label)
    if not subject_key or subject_key not in GRADE_SUBJECTS.get(grade, []):
        await update.message.reply_text("نام درس با پایه انتخاب‌شده سازگار نیست؛ نام درس را مانند «علوم» یا «ریاضی» بنویسید.")
        return
    ctx.user_data.pop("awaiting_doc_details", None)
    ctx.user_data.pop("awaiting_doc_upload_id", None)
    subject = SUBJECTS[subject_key]["label"]
    safe_topic = re.sub(r"[^\w\u0600-\u06FF]+", "_", topic)[:35] or "document"
    await update.message.reply_text("در حال آماده‌سازی خروجی بر اساس متن فایل... ⏳")
    try:
        if action in ("lesson", "content"):
            data = await asyncio.to_thread(
                generate_teacher_material, action, GRADE_NAMES[grade], subject,
                topic, source["text"], call_ai, parse_json_safe
            )
            output = f"cache/document_{action}_{update.effective_chat.id}_{source.get('upload_id')}_{safe_topic}.html"
            await asyncio.to_thread(
                create_teacher_material_html, output, action, GRADE_NAMES[grade],
                subject, topic, data
            )
            label = "طرح درس" if action == "lesson" else "محتوای آموزشی"
            filename = f"{label}_{subject}.html"
        elif action == "quiz":
            questions = await asyncio.to_thread(
                generate_questions_mixed, grade, subject, topic, source["text"], 5, "m", "mix"
            )
            if not questions:
                raise ValueError("از متن فایل سؤال معتبری تولید نشد.")
            output = f"cache/document_quiz_{update.effective_chat.id}_{source.get('upload_id')}_{safe_topic}.pdf"
            await asyncio.to_thread(
                create_quiz_pdf, output, GRADE_NAMES[grade], subject, topic, questions,
                RUNTIME_SETTINGS["school_name"], DIFF_LABELS["m"]
            )
            label = "نمونه سؤال"
            filename = f"نمونه_سوال_{subject}.pdf"
        else:
            data = await asyncio.to_thread(
                generate_worksheet_data, grade, subject, topic, source["text"], 5, "m"
            )
            output = f"cache/document_worksheet_{update.effective_chat.id}_{source.get('upload_id')}_{safe_topic}.pdf"
            await asyncio.to_thread(
                create_worksheet_pdf, output, GRADE_NAMES[grade], subject, topic, data,
                RUNTIME_SETTINGS["school_name"], DIFF_LABELS["m"]
            )
            label = "کاربرگ"
            filename = f"کاربرگ_{subject}.pdf"
    except Exception as exc:
        print("Document-based material generation failed:", repr(exc)[:500])
        await update.message.reply_text(f"ساخت خروجی کامل نشد: {str(exc)[:180]}")
        return
    try:
        with open(output, "rb") as file:
            await update.effective_chat.send_document(
                document=file, filename=filename,
                caption=f"{label} | {GRADE_NAMES[grade]} | {subject}\nمبحث: {topic}\nمنبع: فایل ارسالی معلم"
            )
    except Exception as exc:
        print("Document output delivery failed:", repr(exc)[:400])
        await update.message.reply_text("فایل آماده شد اما ارسال آن ناموفق بود. لطفاً دوباره تلاش کنید؛ متن منبع هنوز در نشست شما موجود است.")
        return
    ctx.user_data.pop("document_source", None)
    ctx.user_data.pop("awaiting_doc_upload_id", None)
    await update.message.reply_text(f"✅ {label} بر اساس متن فایل آماده شد.")

async def on_text_general(update, ctx):
    text = (update.message.text or "").strip()
    if "منوی اصلی" in text: ctx.user_data.pop("awaiting_tg_answer", None); await menu_home(update, ctx); return
    if ctx.user_data.get("awaiting_doc_details"):
        await process_document_request(update, ctx, text)
        return
    if ctx.user_data.get("awaiting_assessment"):
        parts = [part.strip() for part in text.split("|", 3)]
        if len(parts) != 4 or not all(parts):
            await update.message.reply_text("لطفاً اطلاعات را با همین قالب بفرستید:\nپایه سوم | علوم | فصل آب | شرح شواهد یادگیری دانش‌آموز")
            return
        grade_label, subject_label, topic, evidence = parts
        ctx.user_data.pop("awaiting_assessment", None)
        await update.message.reply_text("در حال تحلیل شواهد و آماده‌سازی بازخورد توصیفی... ⏳")
        try:
            assessment = await asyncio.to_thread(
                generate_descriptive_assessment, grade_label, subject_label, topic,
                evidence, call_ai, parse_json_safe
            )
            safe_topic = re.sub(r"[^\\w\\u0600-\\u06FF]+", "_", topic)[:35]
            output = f"cache/assessment_{update.effective_chat.id}_{safe_topic}.html"
            await asyncio.to_thread(create_assessment_html, output, grade_label, subject_label, topic, assessment)
        except Exception as exc:
            print("Descriptive assessment failed:", repr(exc)[:500])
            await update.message.reply_text(f"ارزشیابی آماده نشد: {str(exc)[:160]}\nلطفاً شواهد را دقیق‌تر بنویسید.")
            return
        await update.message.reply_text(
            f"سطح پیشنهادی: {assessment['level']}\nتوجه: ثبت نهایی فقط با تأیید معلم انجام می‌شود."
        )
        with open(output, "rb") as file:
            await update.effective_chat.send_document(
                document=file, filename=f"ارزشیابی_توصیفی_{subject_label}.html",
                caption=f"📊 ارزشیابی توصیفی | {grade_label} | {subject_label}\n📖 {topic}"
            )
        return
    section_routes = {
        "طراحی آزمون": "quiz",
        "طرح درس": "lesson",
        "محتوای آموزشی": "content",
        "طراحی کاربرگ": "worksheet",
        "بازی و فعالیت": "game",
    }
    for label, section in section_routes.items():
        if label in text:
            await menu_books(update, ctx)
            ctx.user_data["section"] = section
            return
    if "ارزشیابی توصیفی" in text:
        ctx.user_data.clear()
        ctx.user_data["awaiting_assessment"] = True
        await update.message.reply_text(
            "📊 برای تهیه بازخورد توصیفی، پایه، درس، مبحث و شواهد یادگیری را در یک پیام بنویسید.\n"
            "قالب: پایه سوم | علوم | فصل آب | دانش‌آموز چرخه آب را درست توضیح می‌دهد اما در تشخیص تبخیر و میعان مشکل دارد.\n"
            "لطفاً نام یا اطلاعات هویتی دانش‌آموز را ارسال نکنید. سطح نهایی را خود معلم تأیید می‌کند."
        )
        return
    if "صفحه خاص" in text: await menu_page(update, ctx); return
    if "راهنما" in text: await menu_help(update, ctx); return
    if "ابزارها و مدیریت" in text or "پنل مدیریت" in text:
        if is_admin(update.effective_user.id): await admin_cmd(update, ctx)
        else: await update.message.reply_text("این بخش فقط برای مدیر فعال است.")
        return
    if ctx.user_data.get("awaiting_page"): await on_page_text(update, ctx); return
    if ctx.user_data.get("awaiting_tg_answer") and ctx.user_data.get("iq"):
        sess = ctx.user_data["iq"]; info = ctx.user_data["awaiting_tg_answer"]; idx = info["q_idx"]; qs = sess["qs"]
        if idx >= len(qs): return
        item = qs[idx]; expected = item.get("answer", "")
        is_ok = norm_answer_text(text) == norm_answer_text(expected) or (len(norm_answer_text(expected)) >= 2 and norm_answer_text(expected) in norm_answer_text(text))
        if is_ok: sess["score"] += 1; res = "✅ آفرین! درست بود."
        else: res = f"❌ پاسخ درست: {tg_math_text(expected)}"
        msg = f"پاسخ شما: {tg_math_text(text)}\n\n{res}"
        if item.get("explain"): msg += f"\n💡 {tg_math_text(item['explain'])}"
        ctx.user_data.pop("awaiting_tg_answer", None)
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{idx+1}")]])); return
    if ctx.user_data.get("awaiting_school"):
        if not is_admin(update.effective_user.id): return
        new_name = text[:60]
        if new_name:
            ok, message = await asyncio.to_thread(save_school_name, new_name)
            await update.message.reply_text(("✅ " if ok else "❌ ") + message)
        else:
            await update.message.reply_text("نام نامعتبر.")
        ctx.user_data["awaiting_school"] = False; return
    await update.message.reply_text("لطفاً از منوی پایین استفاده کنید یا /start را بزنید.", reply_markup=main_menu_keyboard(update.effective_user.id))

async def error_handler(update, ctx):
    print("Error:", ctx.error)
    try:
        if isinstance(update, Update) and update.callback_query: await update.callback_query.answer("خطا رخ داد.", show_alert=False)
    except Exception: pass

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")
    load_runtime_settings()
    app = ApplicationBuilder().token(BOT_TOKEN).build(); app.add_error_handler(error_handler)
    app.add_handler(CommandHandler("start", start)); app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(on_enter, pattern=r"^enter$"))
    app.add_handler(CallbackQueryHandler(on_home, pattern=r"^home$"))
    app.add_handler(CallbackQueryHandler(on_grade, pattern=r"^grade:"))
    app.add_handler(CallbackQueryHandler(on_subject, pattern=r"^subj:"))
    app.add_handler(CallbackQueryHandler(on_iq_topic, pattern=r"^iqtopic:"))
    app.add_handler(CallbackQueryHandler(on_chapter, pattern=r"^ch:"))
    app.add_handler(CallbackQueryHandler(show_mode_keyboard_again, pattern=r"^mback:"))
    app.add_handler(CallbackQueryHandler(on_mode_choice, pattern=r"^mode:"))
    app.add_handler(CallbackQueryHandler(on_difficulty_choice, pattern=r"^diff:"))
    app.add_handler(CallbackQueryHandler(on_qtype_choice, pattern=r"^qt:"))
    app.add_handler(CallbackQueryHandler(on_qnum_final, pattern=r"^qn:"))
    app.add_handler(CallbackQueryHandler(on_pgstart, pattern=r"^pgstart:"))
    app.add_handler(CallbackQueryHandler(on_pgsubj, pattern=r"^pgsubj:"))
    app.add_handler(CallbackQueryHandler(on_iq_answer, pattern=r"^ans:"))
    app.add_handler(CallbackQueryHandler(on_iq_reveal, pattern=r"^rev:"))
    app.add_handler(CallbackQueryHandler(on_iq_self, pattern=r"^self:"))
    app.add_handler(CallbackQueryHandler(on_iq_next, pattern=r"^iqnext:"))
    app.add_handler(CallbackQueryHandler(on_mc_start, pattern=r"^mcstart:"))
    app.add_handler(CallbackQueryHandler(on_mc_toggle, pattern=r"^mct:"))
    app.add_handler(CallbackQueryHandler(on_mc_all, pattern=r"^mcall$"))
    app.add_handler(CallbackQueryHandler(on_mc_clear, pattern=r"^mcclr$"))
    app.add_handler(CallbackQueryHandler(on_mc_done, pattern=r"^mcdone$"))
    app.add_handler(CallbackQueryHandler(on_document_action, pattern=r"^docact:"))
    app.add_handler(CallbackQueryHandler(admin_panel_cb, pattern=r"^admin_"))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo_upload))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document_upload))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text_general))
    app.run_polling()

if __name__ == "__main__":
    main()
