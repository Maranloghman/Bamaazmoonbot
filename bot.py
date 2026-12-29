import os
import re
import json
import gzip
import html
import ast
import time
import asyncio
import requests
import fitz
import google.generativeai as genai
import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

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

GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-120b",
    "qwen/qwen3.6-27b",
]

os.makedirs("cache", exist_ok=True)

GRADE_NAMES = {4: "پایه چهارم دبستان", 5: "پایه پنجم دبستان", 6: "پایه ششم دبستان"}

SUBJECTS = {
    "math": {"label": "ریاضی"},
    "farsi": {"label": "فارسی"},
    "science": {"label": "علوم"},
    "social": {"label": "تعلیمات اجتماعی"},
}

DIFF_LABELS = {
    "e": "آسان",
    "m": "متوسط",
    "h": "دشوار",
}

DIFF_DESC = {
    "e": "سوالات پایه و مستقیم، اعداد کوچک و مفاهیم اصلی درس",
    "m": "سوالات چندمرحله‌ای و کاربردی در حد تمرین‌های کتاب",
    "h": "سوالات چالشی، ترکیبی از چند مفهوم و استدلالی",
}

QTYPE_LABELS = {
    "mcq": "تستی (چهارگزینه‌ای)",
    "tf": "صحیح / غلط",
    "blank": "جای خالی",
    "short": "پاسخ کوتاه",
    "mix": "ترکیبی (همه انواع)",
}

BOOKS_INDEX = None
CHAPTERS_PRECOMPUTED = None
FONTS_REGISTERED = False
RUNTIME_SETTINGS = {"school_name": "آموزشگاه"}

AI_CACHE = {}
LAST_AI_CALL = 0.0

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

def is_admin(user_id: int) -> bool:
    return bool(ADMIN_ID) and str(user_id) == str(ADMIN_ID)

def to_fa_digits(text):
    return str(text).translate(FA_DIGITS)

def to_ascii_digits(text):
    return str(text).translate(EN_DIGITS)

# ---------------- عبارات ریاضی ----------------

_TERM = r"(?:[0-9]+\s+[0-9]+/[0-9]+|[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]+)?)"
_OP = r"[+\-×÷=<>≤≥≠±*/^−]"
_EXPR = f"{_TERM}(?:\\s*{_OP}\\s*{_TERM})+"

MATH_TOKEN_PAT = re.compile(
    f"(?<![0-9/])({_EXPR}|[0-9]+\\s+[0-9]+/[0-9]+|[0-9]+/[0-9]+)(?![0-9/])"
)

def normalize_math_text(s: str) -> str:
    s = str(s or "")
    s = to_ascii_digits(s)
    s = s.replace("／", "/").replace("−", "-")
    s = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", s)
    s = re.sub(r"(\d)\s*و\s*(\d+\s*/\s*\d+)", r"\1 \2", s)
    s = re.sub(r"(\d)\s*/\s*(\d)", r"\1/\2", s)
    s = re.sub(r"(?<=\d)\u200c(?=\d)", " ", s)
    s = re.sub(r"(?<![\d/])(\d)-(?=\d+/\d+)", r"\1 ", s)
    s = re.sub(r"(?<=[0-9/])\s*([+×÷*=<>])\s*(?=[0-9])", r" \1 ", s)
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s

def fa(text):
    s = str(text or "").replace("\u00A0", " ")
    s = normalize_math_text(s)
    try:
        reshaped = arabic_reshaper.reshape(s)
    except Exception:
        reshaped = s
    try:
        try:
            disp = get_display(reshaped, base_dir="R")
        except TypeError:
            disp = get_display(reshaped)
    except Exception:
        disp = reshaped
    disp = re.sub(r"[\u202A-\u202E\u2066-\u2069]", "", disp)
    return disp.translate(FA_DIGITS)

def fa_num(text):
    return to_fa_digits(str(text))

def split_tokens(text):
    s = normalize_math_text(str(text or ""))
    tokens = []
    pos = 0
    for m in MATH_TOKEN_PAT.finditer(s):
        if m.start() > pos:
            for w in s[pos:m.start()].split():
                tokens.append(("word", w))
        tokens.append(("math", m.group(0)))
        pos = m.end()
    if pos < len(s):
        for w in s[pos:].split():
            tokens.append(("word", w))
    return tokens

MATH_FONT_REG = "Vazirmatn-Regular"
MATH_FONT_BOLD = "Vazirmatn-Bold"

def parse_math_items(expr: str):
    s = normalize_math_text(expr)
    items = []
    pos = 0
    pat = re.compile(
        r"(\d+)\s+(\d+)/(\d+)|(\d+)/(\d+)|√\s*(\d+)|(\d+(?:\.\d+)?)|([+\-×÷=<>≤≥≠±^])"
    )
    for m in pat.finditer(s):
        if m.start() > pos:
            rest = s[pos:m.start()].strip()
            if rest:
                items.append(("text", rest))
        if m.group(1) and m.group(2) and m.group(3):
            items.append(("mixed", m.group(1), m.group(2), m.group(3)))
        elif m.group(4) and m.group(5):
            items.append(("frac", m.group(4), m.group(5)))
        elif m.group(6):
            items.append(("sqrt", m.group(6)))
        elif m.group(7):
            items.append(("num", m.group(7)))
        elif m.group(8):
            items.append(("op", m.group(8)))
        pos = m.end()
    if pos < len(s):
        rest = s[pos:].strip()
        if rest:
            items.append(("text", rest))
    return items

def measure_math(expr: str, fs: float, font_name: str, c) -> tuple:
    items = parse_math_items(expr)
    w_total = 0.0
    h_total = fs * 1.25
    space = fs * 0.25
    for idx, it in enumerate(items):
        if idx > 0:
            w_total += space
        kind = it[0]
        if kind == "mixed":
            _, whole, num, den = it
            w_whole = c.stringWidth(fa_num(whole), font_name, fs)
            sub_fs = fs * 0.72
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_frac = max(w_num, w_den) + fs * 0.16
            w_total += w_whole + fs * 0.10 + w_frac
            h_total = max(h_total, fs * 1.4)
        elif kind == "frac":
            _, num, den = it
            sub_fs = fs * 0.72
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_total += max(w_num, w_den) + fs * 0.16
            h_total = max(h_total, fs * 1.4)
        elif kind == "sqrt":
            _, num = it
            w_total += c.stringWidth("√", font_name, fs) + c.stringWidth(fa_num(num), font_name, fs) + fs * 0.1
        elif kind == "num":
            _, num = it
            w_total += c.stringWidth(fa_num(num), font_name, fs)
        elif kind == "op":
            _, op = it
            w_total += c.stringWidth(op, font_name, fs)
        else:
            _, txt = it
            w_total += c.stringWidth(fa(txt), font_name, fs)
    return w_total, h_total

def draw_math_expr(c, x_left: float, y_center: float, expr: str, fs: float, font_name: str, color):
    items = parse_math_items(expr)
    space = fs * 0.25
    sub_fs = fs * 0.72
    x = x_left
    c.saveState()
    c.setFillColor(color)
    c.setStrokeColor(color)
    for idx, it in enumerate(items):
        if idx > 0:
            x += space
        kind = it[0]
        if kind == "mixed":
            _, whole, num, den = it
            c.setFont(font_name, fs)
            w_whole = c.stringWidth(fa_num(whole), font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(whole))
            x += w_whole + fs * 0.10
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_frac = max(w_num, w_den) + fs * 0.16
            bar_y = y_center + fs * 0.02
            c.setLineWidth(max(0.8, fs * 0.07))
            c.line(x, bar_y, x + w_frac, bar_y)
            c.setFont(font_name, sub_fs)
            c.drawCentredString(x + w_frac / 2, bar_y + fs * 0.14, fa_num(num))
            c.drawCentredString(x + w_frac / 2, bar_y - sub_fs * 0.88, fa_num(den))
            x += w_frac
        elif kind == "frac":
            _, num, den = it
            w_num = c.stringWidth(fa_num(num), font_name, sub_fs)
            w_den = c.stringWidth(fa_num(den), font_name, sub_fs)
            w_frac = max(w_num, w_den) + fs * 0.16
            bar_y = y_center + fs * 0.02
            c.setLineWidth(max(0.8, fs * 0.07))
            c.line(x, bar_y, x + w_frac, bar_y)
            c.setFont(font_name, sub_fs)
            c.drawCentredString(x + w_frac / 2, bar_y + fs * 0.14, fa_num(num))
            c.drawCentredString(x + w_frac / 2, bar_y - sub_fs * 0.88, fa_num(den))
            x += w_frac
        elif kind == "sqrt":
            _, num = it
            c.setFont(font_name, fs)
            w_root = c.stringWidth("√", font_name, fs)
            c.drawString(x, y_center - fs * 0.32, "√")
            x += w_root
            w_n = c.stringWidth(fa_num(num), font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(num))
            c.setLineWidth(max(0.7, fs * 0.06))
            c.line(x, y_center + fs * 0.48, x + w_n + fs * 0.06, y_center + fs * 0.48)
            x += w_n + fs * 0.06
        elif kind == "num":
            _, num = it
            c.setFont(font_name, fs)
            w_n = c.stringWidth(fa_num(num), font_name, fs)
            c.drawString(x, y_center - fs * 0.32, fa_num(num))
            x += w_n
        elif kind == "op":
            _, op = it
            c.setFont(font_name, fs)
            w_op = c.stringWidth(op, font_name, fs)
            c.drawString(x, y_center - fs * 0.32, op)
            x += w_op
        else:
            _, txt = it
            c.setFont(font_name, fs)
            t = fa(txt)
            w_t = c.stringWidth(t, font_name, fs)
            c.drawString(x, y_center - fs * 0.32, t)
            x += w_t
    c.restoreState()

def measure_token(tok, font_name, font_size, c):
    kind, val = tok
    if kind == "math":
        w, h = measure_math(val, font_size, font_name, c)
        return ("math", val, w, h)
    else:
        w = c.stringWidth(fa(val), font_name, font_size)
        return ("word", val, w, font_size * 1.25)

def wrap_mixed_lines(text, font_name, font_size, max_width, c):
    tokens = split_tokens(text)
    space_w = font_size * 0.35
    measured = [measure_token(t, font_name, font_size, c) for t in tokens]
    lines = []
    cur = []
    cur_w = 0
    for item in measured:
        add_w = item[2] + (space_w if cur else 0)
        if cur_w + add_w > max_width and cur:
            lines.append(cur)
            cur = [item]
            cur_w = item[2]
        else:
            cur.append(item)
            cur_w += add_w
    if cur:
        lines.append(cur)
    return lines

def line_height_for(line, font_size):
    h = font_size * 1.45
    for it in line:
        if it[0] == "math":
            h = max(h, it[3] + 4)
    return h

def draw_mixed_line(c, x_right, y_center, line, font_name, font_size, space_w=None, color=COLOR_TEXT):
    if space_w is None:
        space_w = font_size * 0.35
    x = x_right
    for it in line:
        if it[0] == "math":
            _, expr, w, h = it
            draw_math_expr(c, x - w, y_center, expr, font_size, font_name, color)
            x -= w + space_w
        else:
            _, val, w, _ = it
            c.setFont(font_name, font_size)
            c.setFillColor(color)
            c.drawString(x - w, y_center - font_size * 0.32, fa(val))
            x -= w + space_w

# ---------------- فونت و کش ----------------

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
                print("فونت:", e)

def register_fonts():
    global FONTS_REGISTERED
    if FONTS_REGISTERED:
        return
    ensure_fonts()
    pdfmetrics.registerFont(TTFont(MATH_FONT_REG, FONT_REG))
    pdfmetrics.registerFont(TTFont(MATH_FONT_BOLD, FONT_BOLD))
    FONTS_REGISTERED = True

def main_menu_keyboard(user_id: int):
    rows = [
        [KeyboardButton("📚 انتخاب کتاب و فصل"), KeyboardButton("🔢 محتوای یک صفحه خاص")],
        [KeyboardButton("🏠 منوی اصلی"), KeyboardButton("ℹ️ راهنما")],
    ]
    if is_admin(user_id):
        rows.append([KeyboardButton("🛠 پنل مدیریت")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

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

def find_book_id(grade, subject_key):
    index = load_books_index()
    key = f"{grade}:{subject_key}"
    if key in index:
        return index[key]["id"]
    return None

def get_book_data(book_id):
    pre = load_precomputed_chapters()
    data = pre.get(str(book_id)) or pre.get(book_id)
    if not data:
        return {"chapters": [], "pages": []}
    if isinstance(data, list):
        return {"chapters": data, "pages": []}
    return {
        "chapters": data.get("chapters", []),
        "pages": data.get("pages", []),
    }

def get_ref_content(subj_key, grade, ref):
    book_id = find_book_id(grade, subj_key)
    if not book_id:
        raise Exception("کتاب در کش پیدا نشد.")
    data = get_book_data(book_id)
    if ref.startswith("c"):
        idx = int(ref[1:])
        chapters = data.get("chapters", [])
        if idx < 0 or idx >= len(chapters):
            raise Exception("فصل پیدا نشد.")
        ch = chapters[idx]
        return {"title": ch["title"], "text": ch["text"], "is_page": False}
    elif ref.startswith("p"):
        page_num = int(ref[1:])
        pages = data.get("pages", [])
        if page_num < 1 or page_num > len(pages):
            raise Exception(f"شماره صفحه باید بین ۱ و {len(pages)} باشد.")
        txt = pages[page_num - 1]
        if len(txt) < 60:
            raise Exception("این صفحه متن کافی ندارد. صفحه دیگری امتحان کنید.")
        return {"title": f"صفحه {page_num}", "text": txt, "is_page": True}
    raise Exception("مرجع نامعتبر است.")

# ---------------- خواندن مقاوم JSON ----------------

def clean_json_text(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.MULTILINE | re.IGNORECASE)
    s = re.sub(r"```$", "", s, flags=re.MULTILINE)
    s = s.replace("“", '"').replace("”", '"').replace("’", "'")
    s = re.sub(r",\s*([\]}])", r"\1", s)
    return s.strip()

def extract_json_block(raw: str, open_ch="[", close_ch="]"):
    s = clean_json_text(raw)
    start = s.find(open_ch)
    end = s.rfind(close_ch)
    if start != -1 and end != -1 and end > start:
        return s[start:end + 1]
    return s

def parse_json_safe(raw: str):
    for candidate in (
        clean_json_text(raw),
        extract_json_block(raw, "[", "]"),
        extract_json_block(raw, "{", "}"),
    ):
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except Exception:
            pass
    candidate = clean_json_text(raw)
    if "[" in candidate and "]" not in candidate:
        candidate += "]"
    if "{" in candidate and "}" not in candidate:
        candidate += "}"
    try:
        return ast.literal_eval(candidate)
    except Exception:
        pass
    raise ValueError("خروجی هوش مصنوعی JSON معتبر نبود")

# ---------------- هوش مصنوعی ----------------

def call_groq(prompt: str, json_mode: bool = False) -> str:
    if not GROQ_KEY:
        raise Exception("GROQ_API_KEY تنظیم نشده")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_KEY}", "Content-Type": "application/json"}
    for model_name in GROQ_MODELS:
        try:
            payload = {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": "تو یک دستیار آموزشی دقیق هستی. فقط خروجی خواسته شده را بده."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 2000,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            if r.status_code == 200:
                data = r.json()
                txt = data["choices"][0]["message"]["content"].strip()
                if txt:
                    return txt
            else:
                print("Groq error:", model_name, r.status_code, r.text[:200])
        except Exception as e:
            print("Groq exception:", e)
    raise Exception("Groq هم جواب نداد")

def call_gemini_once(prompt: str, json_mode: bool = False) -> str:
    last_err = None
    for model_name in MODEL_CANDIDATES:
        try:
            m = genai.GenerativeModel(model_name)
            gen_cfg = {"temperature": 0.2, "max_output_tokens": 1800}
            if json_mode:
                gen_cfg["response_mime_type"] = "application/json"
            resp = m.generate_content(
                prompt,
                generation_config=gen_cfg,
                request_options={"timeout": 50},
            )
            txt = (resp.text or "").strip()
            if txt:
                return txt
        except Exception as e:
            last_err = e
            print("Gemini error:", model_name, str(e)[:150])
    raise last_err if last_err else Exception("Gemini جواب نداد")

def call_ai(prompt: str, json_mode: bool = False) -> str:
    global LAST_AI_CALL
    cache_key = str(hash(prompt))
    if cache_key in AI_CACHE:
        return AI_CACHE[cache_key]
    now = time.time()
    wait_s = 3 - (now - LAST_AI_CALL)
    if wait_s > 0:
        time.sleep(wait_s)
    LAST_AI_CALL = time.time()
    try:
        txt = call_gemini_once(prompt, json_mode=json_mode)
        AI_CACHE[cache_key] = txt
        return txt
    except Exception as e:
        print("Gemini failed, switching to Groq...", str(e)[:150])
        txt = call_groq(prompt, json_mode=json_mode)
        AI_CACHE[cache_key] = txt
        return txt

# ---------------- تولید سوالات ترکیبی ----------------

def normalize_question_item(q):
    if not isinstance(q, dict):
        return None
    qtype = str(q.get("type", "mcq")).strip().lower()
    if qtype not in ("mcq", "tf", "blank", "short"):
        qtype = "mcq"
    qtext = normalize_math_text(str(q.get("q", "")).strip())
    if not qtext:
        return None
    explain = normalize_math_text(str(q.get("explain", "")).strip())
    opts = q.get("options", [])
    ans = q.get("answer", None)

    if qtype == "mcq":
        if not isinstance(opts, list) or len(opts) != 4:
            return None
        cleaned = []
        for o in opts:
            o = str(o).strip()
            o = re.sub(r"^\s*(?:[الفبجد]\s*[\)\-\.])\s*", "", o)
            cleaned.append(normalize_math_text(o))
        if any(not c for c in cleaned):
            return None
        if not isinstance(ans, int) or not (0 <= ans < 4):
            return None
        return {"type": "mcq", "q": qtext, "options": cleaned, "answer": ans, "explain": explain}
    elif qtype == "tf":
        if isinstance(ans, str):
            a_low = to_ascii_digits(ans.strip()).lower()
            if a_low in ("true", "درست", "صحیح", "1", "بله"):
                ans = 0
            elif a_low in ("false", "غلط", "نادرست", "0", "خیر"):
                ans = 1
        if ans not in (0, 1):
            return None
        return {"type": "tf", "q": qtext, "options": ["صحیح", "غلط"], "answer": ans, "explain": explain}
    elif qtype == "blank":
        if ans is None:
            return None
        ans_txt = normalize_math_text(str(ans).strip())
        if not ans_txt:
            return None
        return {"type": "blank", "q": qtext, "options": [], "answer": ans_txt, "explain": explain}
    else:
        if ans is None:
            return None
        ans_txt = normalize_math_text(str(ans).strip())
        if not ans_txt:
            return None
        return {"type": "short", "q": qtext, "options": [], "answer": ans_txt, "explain": explain}

def generate_questions_mixed(grade, book_title, title, text, n, difficulty, qtype_mode):
    snippet = text[:5000]
    diff_label = DIFF_LABELS.get(difficulty, "متوسط")
    diff_desc = DIFF_DESC.get(difficulty, "")

    if qtype_mode == "mcq":
        types_inst = "همهٔ سوالات از نوع چهارگزینه‌ای (type=\"mcq\") باشند."
    elif qtype_mode == "tf":
        types_inst = "همهٔ سوالات از نوع صحیح/غلط (type=\"tf\") باشند."
    elif qtype_mode == "blank":
        types_inst = "همهٔ سوالات از نوع جای خالی (type=\"blank\") باشند و در متن سوال جای خالی را با «.......» نشان بده."
    elif qtype_mode == "short":
        types_inst = "همهٔ سوالات از نوع پاسخ کوتاه (type=\"short\") باشند."
    else:
        types_inst = (
            "سوالات ترکیبی از همهٔ انواع باشند: حدوداً ۴۰٪ چهارگزینه‌ای (mcq)، "
            "۲۰٪ صحیح/غلط (tf)، ۲۰٪ جای خالی (blank) و ۲۰٪ پاسخ کوتاه (short)."
        )

    prompt = f"""تو یک معلم {GRADE_NAMES.get(grade, str(grade))} هستی.
از کتاب «{book_title}» و بخش «{title}» دقیقاً {n} سوال بساز.

سطح دشواری: {diff_label} ({diff_desc}).
{types_inst}

قواعد کلی:
- سطح سوال مناسب دانش‌آموز {GRADE_NAMES.get(grade, str(grade))} باشد.
- در فارسی از اصطلاحات درست کتاب درسی استفاده کن.
- اعداد مخلوط را با فاصله بنویس (مثال: 2 1/3). کسرها را به شکل a/b بنویس (مثال: 7/3).
- خروجی فقط یک شیء JSON معتبر باشد با کلید "questions" که آرایه‌ای از سوال‌هاست، بدون ``` و بدون توضیح اضافه.

ساختار هر سوال:
- برای mcq: {{"type":"mcq","q":"...","options":["...","...","...","..."],"answer":0,"explain":"..."}}
- برای tf: {{"type":"tf","q":"...","options":["صحیح","غلط"],"answer":0,"explain":"..."}}
- برای blank: {{"type":"blank","q":"... ....... ...","options":[],"answer":"پاسخ کوتاه","explain":"..."}}
- برای short: {{"type":"short","q":"...","options":[],"answer":"پاسخ نمونه کوتاه","explain":"..."}}

متن:
{snippet}
"""
    last_err = None
    for attempt in range(2):
        raw = call_ai(prompt, json_mode=True)
        try:
            data = parse_json_safe(raw)
            if isinstance(data, dict):
                data = data.get("questions") or data.get("items") or []
            if not isinstance(data, list):
                raise ValueError("لیست سوال‌ها پیدا نشد")
            valid = []
            for q in data:
                nq = normalize_question_item(q)
                if nq:
                    valid.append(nq)
            if valid:
                return valid[:n]
        except Exception as e:
            last_err = e
            print("Mixed question JSON error (attempt", attempt + 1, "):", e)
    if last_err:
        raise last_err
    return []

def generate_summary_data(grade, book_title, title, text):
    snippet = text[:4500]
    prompt = f"""تو یک معلم {GRADE_NAMES.get(grade, str(grade))} هستی.
از متن زیر (کتاب «{book_title}»، بخش «{title}») یک خلاصه کوتاه، ۵ نکته کلیدی و ۳ سوال خودآزمایی با جواب بساز.
فارسی روان و ساده، مناسب دانش‌آموز {GRADE_NAMES.get(grade, str(grade))}.
در عبارات ریاضی از اصطلاحات استاندارد کتاب درسی استفاده کن و اعداد مخلوط را با فاصله بنویس (مثال: 2 1/3 و 7/3).
خروجی فقط یک شیء JSON معتبر باشد، بدون ``` و بدون توضیح اضافه:
{{
  "summary": "متن خلاصه کوتاه...",
  "key_points": ["نکته ۱", "نکته ۲", "نکته ۳", "نکته ۴", "نکته ۵"],
  "self_test": [
    {{"q": "سوال ۱", "a": "جواب ۱"}},
    {{"q": "سوال ۲", "a": "جواب ۲"}},
    {{"q": "سوال ۳", "a": "جواب ۳"}}
  ]
}}
متن:
{snippet}
"""
    raw = call_ai(prompt, json_mode=True)
    try:
        data = parse_json_safe(raw)
        if not isinstance(data, dict):
            raise ValueError("ساختار خلاصه نامعتبر است")
        return {
            "summary": normalize_math_text(str(data.get("summary", "")).strip()),
            "key_points": [normalize_math_text(str(x).strip()) for x in data.get("key_points", [])][:7],
            "self_test": [
                {
                    "q": normalize_math_text(str(item.get("q", "")).strip()),
                    "a": normalize_math_text(str(item.get("a", "")).strip()),
                }
                for item in data.get("self_test", [])
                if isinstance(item, dict) and item.get("q")
            ][:5],
        }
    except Exception as e:
        print("Summary JSON parse error:", e)
        return {"summary": normalize_math_text(clean_json_text(raw)[:800]), "key_points": [], "self_test": []}

# ---------------- HTML (KaTeX) ----------------

def math_to_latex(expr: str) -> str:
    s = to_ascii_digits(str(expr or ""))
    s = re.sub(r"√\s*\(([^)]+)\)", r"\\sqrt{\1}", s)
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"\\sqrt{\1}", s)
    s = re.sub(r"(?<![\d.])(\d+)\s+(\d+)/(\d+)(?![\d.])", r"\1\\frac{\2}{\3}", s)
    s = re.sub(r"(?<![\d.])(\d+)/(\d+)(?![\d.])", r"\\frac{\1}{\2}", s)
    for ch, exp in [("²", "2"), ("³", "3"), ("⁴", "4"), ("⁰", "0"), ("¹", "1")]:
        s = s.replace(ch, f"^{exp}")
    s = re.sub(r"\^(\d+)", r"^{\1}", s)
    s = s.replace("×", " \\times ").replace("÷", " \\div ").replace("·", " \\cdot ")
    s = s.replace("≤", " \\leq ").replace("≥", " \\geq ").replace("≠", " \\neq ")
    s = s.replace("±", " \\pm ").replace("≈", " \\approx ").replace("∞", " \\infty ")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def html_math_text(text):
    s = normalize_math_text(str(text or ""))
    parts = []
    pos = 0
    def esc(t):
        return to_fa_digits(html.escape(t, quote=False))
    for m in MATH_TOKEN_PAT.finditer(s):
        if m.start() > pos:
            parts.append(esc(s[pos:m.start()]))
        latex = math_to_latex(m.group(0))
        if latex:
            safe_latex = latex.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            parts.append(f'<span class="math">\\({safe_latex}\\)</span>')
        pos = m.end()
    if pos < len(s):
        parts.append(esc(s[pos:]))
    return "".join(parts)

KATEX_HEAD = """
    <link href="https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/Vazirmatn-font-face.css" rel="stylesheet" type="text/css" />
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css">
    <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js"></script>
    <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/contrib/auto-render.min.js"></script>
"""

def create_summary_html(out_path, grade_label, subject_label, title, data):
    summary_html = html_math_text(data.get("summary", ""))
    key_points = data.get("key_points", [])
    self_test = data.get("self_test", [])

    points_html = ""
    for i, pt in enumerate(key_points, 1):
        points_html += f'<li><span class="point-num">{to_fa_digits(i)}</span><div class="point-text">{html_math_text(pt)}</div></li>'

    quiz_html = ""
    for i, item in enumerate(self_test, 1):
        quiz_html += f"""
        <details class="quiz-item">
            <summary>{to_fa_digits(i)}. {html_math_text(item.get('q', ''))}</summary>
            <div class="answer">✅ {html_math_text(item.get('a', ''))}</div>
        </details>"""

    full_title = html.escape(f"{subject_label} - {grade_label} - {title}", quote=False)

    html_content = f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{full_title}</title>
    {KATEX_HEAD}
    <script>
      window.addEventListener('DOMContentLoaded', function() {{
        if (window.renderMathInElement) {{
          renderMathInElement(document.body, {{delimiters:[{{left:'\\\\(',right:'\\\\)',display:false}}]}});
        }}
      }});
    </script>
    <style>
        :root {{
            --primary: #1E3A8A; --accent: #2563EB; --gold: #D97706; --gold-light: #FEF3C7;
            --green: #059669; --green-bg: #ECFDF5; --green-border: #A7F3D0;
            --bg: #F1F5F9; --card: #FFFFFF; --text: #1E293B; --muted: #64748B; --border: #CBD5E1;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: 'Vazirmatn', Tahoma, sans-serif; background: var(--bg); color: var(--text); line-height: 1.9; padding: 16px; }}
        .container {{ max-width: 720px; margin: 0 auto; }}
        .math {{ direction: ltr; unicode-bidi: isolate; }}
        .header {{
            background: linear-gradient(135deg, var(--primary), var(--accent));
            color: #fff; border-radius: 16px; padding: 22px 20px; margin-bottom: 20px;
            position: relative; overflow: hidden; box-shadow: 0 8px 20px rgba(30, 58, 138, 0.25);
        }}
        .header::before {{ content: ""; position: absolute; right: 0; top: 0; bottom: 0; width: 10px; background: var(--gold); }}
        .header h1 {{ font-size: 1.25rem; margin-bottom: 6px; }}
        .header p {{ font-size: 0.9rem; color: #DBEAFE; }}
        .badge {{ display: inline-block; background: var(--gold-light); color: var(--gold); font-size: 0.75rem; font-weight: bold; padding: 3px 10px; border-radius: 20px; margin-top: 8px; }}
        .card {{ background: var(--card); border-radius: 14px; padding: 18px; margin-bottom: 18px; border: 1px solid var(--border); box-shadow: 0 3px 10px rgba(0,0,0,0.03); }}
        .section-title {{ font-size: 1.05rem; color: var(--primary); margin-bottom: 12px; padding-bottom: 8px; border-bottom: 2px solid var(--gold); display: inline-block; }}
        .summary-text {{ font-size: 0.96rem; text-align: justify; }}
        .key-points {{ list-style: none; }}
        .key-points li {{ display: flex; align-items: flex-start; gap: 12px; background: #F8FAFC; border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; border: 1px solid #E2E8F0; }}
        .point-num {{ background: var(--accent); color: #fff; min-width: 26px; height: 26px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 0.85rem; font-weight: bold; margin-top: 3px; }}
        details.quiz-item {{ background: #F8FAFC; border: 1px solid var(--border); border-radius: 12px; margin-bottom: 10px; overflow: hidden; }}
        details.quiz-item[open] {{ background: var(--green-bg); border-color: var(--green-border); }}
        details.quiz-item summary {{ cursor: pointer; padding: 13px 15px; font-weight: bold; font-size: 0.95rem; list-style: none; display: flex; justify-content: space-between; align-items: center; }}
        details.quiz-item summary::-webkit-details-marker {{ display: none; }}
        details.quiz-item summary::after {{ content: "مشاهده جواب 👇"; font-size: 0.75rem; color: var(--accent); background: #EFF6FF; padding: 3px 9px; border-radius: 15px; white-space: nowrap; }}
        details.quiz-item[open] summary::after {{ content: "بستن جواب 👆"; color: var(--green); background: #D1FAE5; }}
        .answer {{ padding: 10px 15px 14px 15px; font-size: 0.92rem; color: #065F46; border-top: 1px dashed var(--green-border); }}
        .footer-note {{ text-align: center; color: var(--muted); font-size: 0.8rem; margin-top: 10px; }}
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>📘 {html_math_text(subject_label)} - {html_math_text(title)}</h1>
        <p>{html_math_text(grade_label)}</p>
        <span class="badge">✦ طراحی هوشمند ✦</span>
    </div>
    <div class="card">
        <h2 class="section-title">📝 خلاصهٔ کوتاه</h2>
        <p class="summary-text">{summary_html}</p>
    </div>"""
    if points_html:
        html_content += f'<div class="card"><h2 class="section-title">💡 نکات کلیدی</h2><ul class="key-points">{points_html}</ul></div>'
    if quiz_html:
        html_content += f'<div class="card"><h2 class="section-title">❓ سوالات خودآزمایی</h2>{quiz_html}</div>'
    html_content += '<p class="footer-note">ربات هوشمند طراحی سوال | برای مشاهده جواب هر سوال روی آن بزنید</p></div></body></html>'
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    return out_path

# ---------------- بازی تعاملی HTML ----------------

def create_game_html(out_path, grade_label, subject_label, title, difficulty, questions):
    safe_title = html.escape(f"{subject_label} - {grade_label} - {title}", quote=False)
    diff_label = DIFF_LABELS.get(difficulty, "متوسط")

    js_questions = []
    for q in questions:
        item = {
            "type": q["type"],
            "q": html_math_text(q["q"]),
            "options": [html_math_text(o) for o in q.get("options", [])],
            "answer": q["answer"],
            "explain": html_math_text(q.get("explain", "")),
        }
        js_questions.append(item)

    questions_json = json.dumps(js_questions, ensure_ascii=False).replace("</", "<\\/")

    html_template = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>__SAFE_TITLE__</title>
    __KATEX_HEAD__
    <style>
        :root {
            --primary: #1E3A8A; --accent: #2563EB; --gold: #D97706; --gold-light: #FEF3C7;
            --green: #059669; --green-bg: #ECFDF5; --red: #DC2626; --red-bg: #FEF2F2;
            --bg: #F1F5F9; --card: #FFFFFF; --text: #1E293B; --muted: #64748B; --border: #CBD5E1;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        body {
            font-family: 'Vazirmatn', Tahoma, sans-serif;
            background: var(--bg); color: var(--text); line-height: 1.8; padding: 14px;
            min-height: 100vh; display: flex; align-items: flex-start; justify-content: center;
        }
        .math { direction: ltr; unicode-bidi: isolate; }
        .app { width: 100%; max-width: 680px; }
        .top-header {
            background: linear-gradient(135deg, var(--primary), var(--accent));
            color: #fff; border-radius: 16px; padding: 18px 18px; margin-bottom: 14px;
            box-shadow: 0 8px 20px rgba(30,58,138,0.25); position: relative; overflow: hidden;
        }
        .top-header::before { content: ""; position: absolute; right: 0; top: 0; bottom: 0; width: 8px; background: var(--gold); }
        .top-header h1 { font-size: 1.15rem; }
        .top-header p { font-size: 0.82rem; color: #DBEAFE; margin-top: 4px; }
        .pill { display: inline-block; background: var(--gold-light); color: var(--gold); font-size: 0.72rem; font-weight: bold; padding: 2px 10px; border-radius: 14px; margin-top: 6px; }
        .card { background: var(--card); border-radius: 16px; padding: 18px; border: 1px solid var(--border); box-shadow: 0 4px 14px rgba(0,0,0,0.04); margin-bottom: 14px; }
        .bar-wrap { background: #E2E8F0; height: 10px; border-radius: 10px; overflow: hidden; margin-bottom: 14px; }
        .bar-fill { height: 100%; width: 0%; background: linear-gradient(90deg, var(--accent), var(--gold)); transition: width 0.35s ease; border-radius: 10px; }
        .stats { display: flex; justify-content: space-between; font-size: 0.85rem; color: var(--muted); margin-bottom: 12px; font-weight: bold; }
        .type-badge { display: inline-block; background: #EFF6FF; color: var(--accent); font-size: 0.75rem; font-weight: bold; padding: 3px 10px; border-radius: 12px; margin-bottom: 10px; border: 1px solid #BFDBFE; }
        .q-text { font-size: 1.08rem; font-weight: bold; margin-bottom: 16px; line-height: 1.9; }
        .options { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
        @media (max-width: 480px) { .options { grid-template-columns: 1fr; } }
        .opt-btn {
            display: flex; align-items: center; gap: 10px; background: #EFF6FF; border: 1.5px solid #BFDBFE;
            border-radius: 12px; padding: 12px 12px; cursor: pointer; font-family: inherit; font-size: 1rem;
            color: var(--text); text-align: right; transition: transform 0.12s, background 0.2s, border-color 0.2s;
            width: 100%;
        }
        .opt-btn:active { transform: scale(0.98); }
        .opt-btn .ltr-badge {
            min-width: 30px; height: 30px; border-radius: 50%; background: var(--accent); color: #fff;
            display: flex; align-items: center; justify-content: center; font-weight: bold; font-size: 0.85rem; flex-shrink: 0;
        }
        .opt-btn.correct { background: var(--green-bg); border-color: var(--green); }
        .opt-btn.correct .ltr-badge { background: var(--green); }
        .opt-btn.wrong { background: var(--red-bg); border-color: var(--red); }
        .opt-btn.wrong .ltr-badge { background: var(--red); }
        .opt-btn:disabled { cursor: default; opacity: 0.92; }
        .input-area { display: flex; gap: 8px; margin-top: 6px; }
        .txt-input {
            flex: 1; font-family: inherit; font-size: 1rem; padding: 11px 12px; border-radius: 12px;
            border: 1.5px solid var(--border); background: #F8FAFC; color: var(--text); text-align: center;
        }
        .txt-input:focus { outline: none; border-color: var(--accent); background: #fff; }
        .btn {
            font-family: inherit; font-weight: bold; font-size: 0.95rem; border: none; border-radius: 12px;
            padding: 11px 18px; cursor: pointer; transition: transform 0.1s, opacity 0.2s;
        }
        .btn:active { transform: scale(0.97); }
        .btn-primary { background: var(--accent); color: #fff; }
        .btn-green { background: var(--green); color: #fff; }
        .btn-gold { background: var(--gold); color: #fff; }
        .btn-ghost { background: #E2E8F0; color: var(--text); }
        .btn-full { width: 100%; margin-top: 10px; }
        .feedback { margin-top: 14px; padding: 12px 14px; border-radius: 12px; font-size: 0.95rem; display: none; }
        .feedback.show { display: block; animation: pop 0.25s ease; }
        .feedback.ok { background: var(--green-bg); border: 1px solid #A7F3D0; color: #065F46; }
        .feedback.no { background: var(--red-bg); border: 1px solid #FECACA; color: #991B1B; }
        .feedback .ans-line { font-weight: bold; margin-bottom: 4px; }
        .feedback .exp-line { font-size: 0.9rem; color: var(--muted); margin-top: 4px; }
        @keyframes pop { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }
        .result-card { text-align: center; }
        .trophy { font-size: 3rem; margin-bottom: 6px; }
        .score-big { font-size: 2rem; font-weight: bold; color: var(--primary); margin: 8px 0; }
        .score-sub { color: var(--muted); font-size: 0.92rem; margin-bottom: 14px; }
        .review-list { text-align: right; margin-top: 14px; }
        .review-item { background: #F8FAFC; border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; font-size: 0.9rem; }
        .review-item .ri-q { font-weight: bold; margin-bottom: 4px; }
        .review-item .ri-a { color: var(--green); font-size: 0.88rem; }
        .review-item .ri-w { color: var(--red); font-size: 0.85rem; }
        .hidden { display: none !important; }
    </style>
</head>
<body>
<div class="app">
    <div class="top-header">
        <h1>🎮 بازی تعاملی — __SAFE_TITLE__</h1>
        <p>سطح: __DIFF_LABEL__ | تعداد سوال: __COUNT_FA__</p>
        <span class="pill">✦ ربات هوشمند طراحی سوال ✦</span>
    </div>

    <div id="start-screen" class="card result-card">
        <div class="trophy">🚀</div>
        <h2 style="color: var(--primary); margin-bottom: 8px;">آماده‌ای برای شروع بازی؟</h2>
        <p style="color: var(--muted); font-size: 0.92rem; margin-bottom: 14px;">
            در این بازی هم سوال چهارگزینه‌ای، هم صحیح/غلط، هم جای خالی و هم پاسخ کوتاه وجود دارد.
            بعد از پاسخ، بازخورد فوری و توضیح نمایش داده می‌شود.
        </p>
        <button class="btn btn-primary btn-full" onclick="startGame()">شروع بازی ▶️</button>
    </div>

    <div id="game-screen" class="hidden">
        <div class="card">
            <div class="bar-wrap"><div id="bar-fill" class="bar-fill"></div></div>
            <div class="stats">
                <span id="progress-txt">سوال ۱</span>
                <span id="score-txt">امتیاز: ۰</span>
            </div>
            <div id="type-badge" class="type-badge"></div>
            <div id="q-text" class="q-text"></div>
            <div id="options-area" class="options"></div>
            <div id="input-area" class="input-area hidden">
                <input id="txt-answer" class="txt-input" type="text" placeholder="پاسخ خود را بنویسید..." autocomplete="off">
                <button id="submit-btn" class="btn btn-primary" onclick="submitTextAnswer()">ثبت</button>
            </div>
            <div id="feedback" class="feedback"></div>
            <button id="next-btn" class="btn btn-green btn-full hidden" onclick="nextQuestion()">سوال بعدی ➡️</button>
        </div>
    </div>

    <div id="result-screen" class="card result-card hidden">
        <div id="trophy" class="trophy">🏆</div>
        <h2 style="color: var(--primary);">پایان بازی!</h2>
        <div id="score-big" class="score-big">۰ از ۰</div>
        <div id="score-sub" class="score-sub"></div>
        <button class="btn btn-primary btn-full" onclick="restartGame()">🔄 بازی مجدد</button>
        <button class="btn btn-ghost btn-full" onclick="toggleReview()">📋 مرور پاسخ‌ها</button>
        <div id="review-list" class="review-list hidden"></div>
    </div>
</div>

<script>
const QUESTIONS = __QUESTIONS_JSON__;
const LETTERS = ["الف", "ب", "ج", "د"];
let currentIdx = 0;
let score = 0;
let answered = false;
let history = [];

function toFa(n) {
    return String(n).replace(/[0-9]/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]);
}

function normalizeAns(t) {
    return String(t || "")
        .replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
        .replace(/[يى]/g, "ی").replace(/ك/g, "ک")
        .replace(/[\s\u200c]+/g, "")
        .replace(/[،,.;؛!؟?]/g, "")
        .toLowerCase();
}

function renderMathIn(el) {
    if (window.renderMathInElement) {
        try {
            renderMathInElement(el, { delimiters: [{ left: "\\(", right: "\\)", display: false }] });
        } catch (e) {}
    }
}

function startGame() {
    document.getElementById("start-screen").classList.add("hidden");
    document.getElementById("game-screen").classList.remove("hidden");
    currentIdx = 0;
    score = 0;
    history = [];
    renderQuestion();
}

function renderQuestion() {
    answered = false;
    const q = QUESTIONS[currentIdx];
    const total = QUESTIONS.length;

    document.getElementById("bar-fill").style.width = ((currentIdx / total) * 100) + "%";
    document.getElementById("progress-txt").textContent = "سوال " + toFa(currentIdx + 1) + " از " + toFa(total);
    document.getElementById("score-txt").textContent = "امتیاز: " + toFa(score);

    const typeNames = { mcq: "چهارگزینه‌ای", tf: "صحیح / غلط", blank: "جای خالی", short: "پاسخ کوتاه" };
    const badge = document.getElementById("type-badge");
    badge.textContent = typeNames[q.type] || "سوال";

    const qTextEl = document.getElementById("q-text");
    qTextEl.innerHTML = q.q;
    renderMathIn(qTextEl);

    const optionsArea = document.getElementById("options-area");
    const inputArea = document.getElementById("input-area");
    const feedback = document.getElementById("feedback");
    const nextBtn = document.getElementById("next-btn");

    feedback.className = "feedback";
    feedback.innerHTML = "";
    nextBtn.classList.add("hidden");
    optionsArea.innerHTML = "";
    inputArea.classList.add("hidden");

    if (q.type === "mcq" || q.type === "tf") {
        optionsArea.classList.remove("hidden");
        const cols = q.type === "tf" ? 2 : 2;
        optionsArea.style.gridTemplateColumns = "1fr 1fr";
        q.options.forEach((opt, idx) => {
            const btn = document.createElement("button");
            btn.className = "opt-btn";
            const badgeSpan = document.createElement("span");
            badgeSpan.className = "ltr-badge";
            badgeSpan.textContent = q.type === "tf" ? (idx === 0 ? "✓" : "✗") : (LETTERS[idx] || idx + 1);
            const txtSpan = document.createElement("span");
            txtSpan.innerHTML = opt;
            btn.appendChild(badgeSpan);
            btn.appendChild(txtSpan);
            btn.onclick = () => answerChoice(idx, btn);
            optionsArea.appendChild(btn);
            renderMathIn(btn);
        });
    } else {
        inputArea.classList.remove("hidden");
        const inp = document.getElementById("txt-answer");
        inp.value = "";
        inp.disabled = false;
        document.getElementById("submit-btn").disabled = false;
        setTimeout(() => inp.focus(), 150);
    }
}

function answerChoice(chosenIdx, btnEl) {
    if (answered) return;
    answered = true;
    const q = QUESTIONS[currentIdx];
    const correct = q.answer;
    const allBtns = document.querySelectorAll("#options-area .opt-btn");
    allBtns.forEach((b, idx) => {
        b.disabled = true;
        if (idx === correct) b.classList.add("correct");
        if (idx === chosenIdx && chosenIdx !== correct) b.classList.add("wrong");
    });
    const isOk = chosenIdx === correct;
    if (isOk) score++;
    history.push({ q: q, chosen: chosenIdx, ok: isOk });
    showFeedback(isOk, q);
}

function submitTextAnswer() {
    if (answered) return;
    const inp = document.getElementById("txt-answer");
    const val = inp.value.trim();
    if (!val) return;
    answered = true;
    inp.disabled = true;
    document.getElementById("submit-btn").disabled = true;

    const q = QUESTIONS[currentIdx];
    const isOk = normalizeAns(val) === normalizeAns(q.answer) || normalizeAns(val).includes(normalizeAns(q.answer)) && normalizeAns(q.answer).length >= 2;
    if (isOk) score++;
    history.push({ q: q, chosen: val, ok: isOk });
    showFeedback(isOk, q);
}

function showFeedback(isOk, q) {
    const feedback = document.getElementById("feedback");
    const nextBtn = document.getElementById("next-btn");
    const scoreTxt = document.getElementById("score-txt");
    scoreTxt.textContent = "امتیاز: " + toFa(score);

    feedback.className = "feedback show " + (isOk ? "ok" : "no");
    let ansText = "";
    if (q.type === "mcq") {
        ansText = "پاسخ درست: " + (LETTERS[q.answer] || "") + ") " + q.options[q.answer];
    } else if (q.type === "tf") {
        ansText = "پاسخ درست: " + q.options[q.answer];
    } else {
        ansText = "پاسخ نمونه: " + q.answer;
    }
    let htmlFb = '<div class="ans-line">' + (isOk ? "✅ آفرین! درست بود." : "❌ اشتباه بود.") + " " + ansText + "</div>";
    if (q.explain) htmlFb += '<div class="exp-line">💡 ' + q.explain + '</div>';
    feedback.innerHTML = htmlFb;
    renderMathIn(feedback);

    const total = QUESTIONS.length;
    nextBtn.textContent = (currentIdx + 1 >= total) ? "مشاهده نتیجه نهایی 🏁" : "سوال بعدی ➡️";
    nextBtn.classList.remove("hidden");
}

function nextQuestion() {
    if (currentIdx + 1 >= QUESTIONS.length) {
        showResult();
        return;
    }
    currentIdx++;
    renderQuestion();
}

function showResult() {
    document.getElementById("game-screen").classList.add("hidden");
    document.getElementById("result-screen").classList.remove("hidden");
    const total = QUESTIONS.length;
    const pct = total ? Math.round((score / total) * 100) : 0;
    document.getElementById("score-big").textContent = toFa(score) + " از " + toFa(total);
    let msg = "";
    let trophy = "🏆";
    if (pct >= 90) { msg = "فوق‌العاده بود! تسلط کامل داری 🌟"; trophy = "🏆"; }
    else if (pct >= 70) { msg = "خیلی خوب بود! کمی تمرین بیشتر عالی‌اش می‌کند 👏"; trophy = "🥇"; }
    else if (pct >= 50) { msg = "قابل قبول بود؛ سوالات اشتباه را یک بار مرور کن 💪"; trophy = "🥈"; }
    else { msg = "نگران نباش! با تمرین دوباره قوی‌تر می‌شوی 📚"; trophy = "📖"; }
    document.getElementById("trophy").textContent = trophy;
    document.getElementById("score-sub").textContent = "درصد موفقیت: " + toFa(pct) + "٪ — " + msg;

    const reviewList = document.getElementById("review-list");
    reviewList.innerHTML = "";
    history.forEach((h, i) => {
        const div = document.createElement("div");
        div.className = "review-item";
        let rightAns = "";
        if (h.q.type === "mcq") rightAns = (LETTERS[h.q.answer] || "") + ") " + h.q.options[h.q.answer];
        else if (h.q.type === "tf") rightAns = h.q.options[h.q.answer];
        else rightAns = h.q.answer;
        div.innerHTML =
            '<div class="ri-q">' + toFa(i + 1) + '. ' + h.q.q + '</div>' +
            '<div class="' + (h.ok ? 'ri-a' : 'ri-w') + '">' + (h.ok ? '✅ درست' : '❌ اشتباه') + ' — پاسخ درست: ' + rightAns + '</div>';
        reviewList.appendChild(div);
        renderMathIn(div);
    });
    reviewList.classList.add("hidden");
}

function toggleReview() {
    document.getElementById("review-list").classList.toggle("hidden");
}

function restartGame() {
    document.getElementById("result-screen").classList.add("hidden");
    document.getElementById("game-screen").classList.remove("hidden");
    startGame();
}

window.addEventListener("DOMContentLoaded", function() {
    if (window.renderMathInElement) {
        try {
            renderMathInElement(document.body, { delimiters: [{ left: "\\(", right: "\\)", display: false }] });
        } catch (e) {}
    }
});
</script>
</body>
</html>
"""
    html_content = (
        html_template
        .replace("__SAFE_TITLE__", safe_title)
        .replace("__KATEX_HEAD__", KATEX_HEAD)
        .replace("__DIFF_LABEL__", diff_label)
        .replace("__COUNT_FA__", to_fa_digits(len(questions)))
        .replace("__QUESTIONS_JSON__", questions_json)
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    return out_path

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
        self.setStrokeColor(COLOR_BORDER); self.setLineWidth(0.7)
        self.line(margin, 44, W - margin, 44)
        self.setStrokeColor(COLOR_GOLD); self.setLineWidth(1.8)
        self.line(W / 2 - 30, 44, W / 2 + 30, 44)
        self.setFont(MATH_FONT_BOLD, 8.5); self.setFillColor(COLOR_PRIMARY)
        self.drawCentredString(W / 2, 29, fa(f"صفحه {self._pageNumber} از {page_count}"))
        self.setFont(MATH_FONT_REG, 8); self.setFillColor(COLOR_MUTED)
        if self.footer_subject:
            self.drawRightString(W - margin, 29, fa(self.footer_subject))
        self.drawString(margin, 29, fa("ربات هوشمند طراحی سوال"))

def draw_rounded_box(c, x, y, w, h, r=8, fill_color=None, stroke_color=None, line_width=1):
    c.saveState()
    if fill_color is not None:
        c.setFillColor(fill_color)
    if stroke_color is not None:
        c.setStrokeColor(stroke_color); c.setLineWidth(line_width)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke_color else 0, fill=1 if fill_color else 0)
    c.restoreState()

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
    c.setFont(MATH_FONT_BOLD, 15.5)
    c.drawRightString(W - margin - 28, banner_y + 40, fa(f"دفترچه آزمون {subject_label}"))
    c.setFont(MATH_FONT_REG, 10.5)
    c.setFillColor(HexColor("#DBEAFE"))
    c.drawRightString(W - margin - 28, banner_y + 18, fa(f"{grade_label}  |  {chapter_title}"))
    c.setFont(MATH_FONT_BOLD, 9.5)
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
    c.setFont(MATH_FONT_BOLD, 10)
    c.drawRightString(W - margin - 14, y_card + 35, fa(f"نام آموزشگاه: {school_name}"))
    c.setFillColor(COLOR_TEXT)
    c.setFont(MATH_FONT_REG, 10)
    c.drawString(margin + 14, y_card + 35, fa("نام و نام خانوادگی: .............................."))
    c.setFont(MATH_FONT_REG, 9.5)
    c.drawRightString(W - margin - 14, y_card + 13, fa("تاریخ آزمون: ....... / ....... / ۱۴۰"))
    c.drawCentredString(W / 2, y_card + 13, fa("کلاس: ................"))
    c.drawString(margin + 14, y_card + 13, fa("نمره: .................."))
    return y_card - 18

TYPE_TAG_LABELS = {
    "mcq": "چهارگزینه‌ای",
    "tf": "صحیح / غلط",
    "blank": "جای خالی",
    "short": "پاسخ کوتاه",
}

def draw_question_block(c, y, idx, q):
    W, H = A4
    margin = 40
    right_x = W - margin
    left_x = margin
    inner_w = W - 2 * margin

    qtype = q.get("type", "mcq")
    q_text = q["q"]
    options = q.get("options", [])

    q_lines = wrap_mixed_lines(q_text, MATH_FONT_BOLD, 10.8, inner_w - 82, c)
    q_line_heights = [line_height_for(l, 10.8) for l in q_lines]
    q_block_h = sum(q_line_heights) + 14

    col_gap = 16
    col_w = (inner_w - col_gap) / 2
    text_max_w = col_w - 42
    opt_lines_list = []
    opt_heights_list = []
    two_col_mode = False

    if qtype in ("mcq", "tf"):
        opt_lines_list = [wrap_mixed_lines(opt, MATH_FONT_REG, 10, text_max_w, c) for opt in options]
        opt_heights_list = [[line_height_for(l, 10) for l in ol] for ol in opt_lines_list]
        max_nlines = max(len(ol) for ol in opt_lines_list)
        two_col_mode = (max_nlines <= 2)

    if qtype in ("mcq", "tf"):
        if two_col_mode:
            rows = [(0, 1), (2, 3)] if len(options) == 4 else [(0, 1)]
            opt_area_h = sum(max(sum(opt_heights_list[a]), sum(opt_heights_list[b])) + 10 for a, b in rows) + 8
        else:
            opt_area_h = sum(sum(hs) + 10 for hs in opt_heights_list) + 8
    elif qtype == "blank":
        opt_area_h = 28
    else:
        opt_area_h = 48

    total_h = q_block_h + opt_area_h + 14
    if y - total_h < 65:
        c.showPage()
        y = H - 55

    draw_rounded_box(c, left_x + 2, y - total_h - 2, inner_w, total_h, r=10, fill_color=COLOR_SHADOW)
    draw_rounded_box(c, left_x, y - total_h, inner_w, total_h, r=10,
                     fill_color=COLOR_WHITE, stroke_color=COLOR_BORDER, line_width=0.7)

    cx = right_x - 18; cy = y - 19
    c.setFillColor(COLOR_PRIMARY); c.circle(cx, cy, 11, stroke=0, fill=1)
    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 10.5)
    c.drawCentredString(cx, cy - 3.5, fa(str(idx)))

    tag = TYPE_TAG_LABELS.get(qtype, "")
    if tag:
        c.setFont(MATH_FONT_REG, 7.8)
        c.setFillColor(COLOR_MUTED)
        c.drawRightString(right_x - 36, cy + 2, fa(f"({tag})"))

    ty = y - 12
    for line, lh in zip(q_lines, q_line_heights):
        y_center = ty - lh / 2
        draw_mixed_line(c, right_x - 38, y_center, line, MATH_FONT_BOLD, 10.8)
        ty -= lh

    ty = y - q_block_h - 4

    if qtype in ("mcq", "tf") and options:
        if two_col_mode:
            bx_r = right_x - 6 - col_w
            bx_l = left_x + 6
            rows = [(0, 1), (2, 3)] if len(options) == 4 else [(0, 1)]
            for row_opts in rows:
                row_h = max(sum(opt_heights_list[row_opts[0]]), sum(opt_heights_list[row_opts[1]])) + 10
                row_y = ty - row_h
                for col_i, opt_i in enumerate(row_opts):
                    bx = bx_r if col_i == 0 else bx_l
                    draw_rounded_box(c, bx, row_y, col_w, row_h - 2, r=7,
                                     fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
                    badge_cx = bx + col_w - 17
                    badge_cy = row_y + (row_h - 2) / 2
                    c.setFillColor(COLOR_ACCENT); c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
                    c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5)
                    c.drawCentredString(badge_cx, badge_cy - 3.2, fa(OPTION_LETTERS[opt_i]))

                    lines = opt_lines_list[opt_i]
                    hs = opt_heights_list[opt_i]
                    total_lh = sum(hs)
                    box_center_y = row_y + (row_h - 2) / 2
                    cur_top = box_center_y + total_lh / 2
                    ly = cur_top
                    for line, lh in zip(lines, hs):
                        y_center = ly - lh / 2
                        draw_mixed_line(c, bx + col_w - 32, y_center, line, MATH_FONT_REG, 10)
                        ly -= lh
                ty -= row_h + 6
        else:
            for opt_i, lines in enumerate(opt_lines_list):
                hs = opt_heights_list[opt_i]
                box_h = sum(hs) + 10
                bx = left_x + 6
                bw = inner_w - 12
                box_y = ty - box_h
                draw_rounded_box(c, bx, box_y, bw, box_h - 2, r=7,
                                 fill_color=COLOR_BLUE_BG, stroke_color=COLOR_BLUE_BORDER, line_width=0.7)
                badge_cx = bx + bw - 17
                badge_cy = box_y + (box_h - 2) / 2
                c.setFillColor(COLOR_ACCENT); c.circle(badge_cx, badge_cy, 9, stroke=0, fill=1)
                c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5)
                c.drawCentredString(badge_cx, badge_cy - 3.2, fa(OPTION_LETTERS[opt_i]))
                total_lh = sum(hs)
                box_center_y = box_y + (box_h - 2) / 2
                cur_top = box_center_y + total_lh / 2
                ly = cur_top
                for line, lh in zip(lines, hs):
                    y_center = ly - lh / 2
                    draw_mixed_line(c, bx + bw - 32, y_center, line, MATH_FONT_REG, 10)
                    ly -= lh
                ty -= box_h + 4
    elif qtype == "blank":
        bx = left_x + 8; bw = inner_w - 16; bh = 24
        draw_rounded_box(c, bx, ty - bh, bw, bh - 2, r=6,
                         fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9.5)
        c.drawRightString(right_x - 18, ty - 15, fa("پاسخ: .................................................."))
    else:
        bx = left_x + 8; bw = inner_w - 16; bh = 44
        draw_rounded_box(c, bx, ty - bh, bw, bh - 2, r=6,
                         fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.6)
        c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9.2)
        c.drawRightString(right_x - 18, ty - 14, fa("پاسخ خود را بنویسید:"))
        c.setStrokeColor(COLOR_BORDER); c.setLineWidth(0.5)
        c.line(left_x + 18, ty - 24, right_x - 18, ty - 24)
        c.line(left_x + 18, ty - 36, right_x - 18, ty - 36)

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
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 12.5)
    c.drawRightString(right_x, y - 10, fa("جدول کلید پاسخ‌ها"))
    c.setStrokeColor(COLOR_GOLD); c.setLineWidth(1.5)
    c.line(right_x - 120, y - 15, right_x, y - 15)
    y -= 28

    # خلاصه کلیدها برای تستی/صحیح‌غلط
    cols = 5; cell_gap = 8
    cell_w = (inner_w - (cols - 1) * cell_gap) / cols
    cell_h = 28
    quick_items = []
    for i, q in enumerate(questions):
        if q.get("type") in ("mcq", "tf"):
            if q["type"] == "mcq":
                val = OPTION_LETTERS[q["answer"]]
            else:
                val = "صحیح" if q["answer"] == 0 else "غلط"
            quick_items.append((i, val))

    if quick_items:
        for idx_quick, (qi, val) in enumerate(quick_items):
            col = idx_quick % cols; row = idx_quick // cols
            x = right_x - (col + 1) * cell_w - col * cell_gap
            cy = y - row * (cell_h + cell_gap) - cell_h
            draw_rounded_box(c, x, cy, cell_w, cell_h, r=6,
                             fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.8)
            c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 8.2)
            c.drawRightString(x + cell_w - 5, cy + 9, fa(f"سوال {qi+1}"))
            c.setFillColor(COLOR_GREEN); c.setFont(MATH_FONT_BOLD, 10.5)
            c.drawCentredString(x + cell_w / 2, cy + 8, fa(val))
        rows_used = (len(quick_items) + cols - 1) // cols
        y -= rows_used * (cell_h + cell_gap) + 24

    if y < 130:
        c.showPage()
        y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10
    c.setFillColor(COLOR_PRIMARY); c.setFont(MATH_FONT_BOLD, 12.5)
    c.drawRightString(right_x, y - 10, fa("پاسخنامه تشریحی"))
    c.setStrokeColor(COLOR_GOLD); c.setLineWidth(1.5)
    c.line(right_x - 120, y - 15, right_x, y - 15)
    y -= 30

    for i, q in enumerate(questions, 1):
        qtype = q.get("type", "mcq")
        q_lines = wrap_mixed_lines(q["q"], MATH_FONT_BOLD, 10.2, inner_w - 54, c)
        q_hs = [line_height_for(l, 10.2) for l in q_lines]
        q_h = sum(q_hs)

        if qtype == "mcq":
            ans_text = f"گزینه صحیح: {OPTION_LETTERS[q['answer']]}) {q['options'][q['answer']]}"
        elif qtype == "tf":
            ans_text = f"پاسخ صحیح: {'صحیح' if q['answer'] == 0 else 'غلط'}"
        elif qtype == "blank":
            ans_text = f"پاسخ: {q['answer']}"
        else:
            ans_text = f"پاسخ نمونه: {q['answer']}"

        ans_lines = wrap_mixed_lines(ans_text, MATH_FONT_BOLD, 9.8, inner_w - 54, c)
        ans_hs = [line_height_for(l, 9.8) for l in ans_lines]
        ans_h = sum(ans_hs)

        explain = q.get("explain", "")
        exp_text = f"توضیح: {explain}" if explain else ""
        exp_lines = wrap_mixed_lines(exp_text, MATH_FONT_REG, 9.2, inner_w - 54, c) if exp_text else []
        exp_hs = [line_height_for(l, 9.2) for l in exp_lines]
        exp_h = sum(exp_hs)

        card_h = max(q_h + 14, 34) + ans_h + 14 + (exp_h + 10 if exp_lines else 0) + 14
        if y - card_h < 70:
            c.showPage()
            y = draw_page_header(c, f"{subject_label} - پاسخ تشریحی", grade_label, chapter_title) - 10

        draw_rounded_box(c, left_x + 2, y - card_h - 2, inner_w, card_h, r=10, fill_color=COLOR_SHADOW)
        draw_rounded_box(c, left_x, y - card_h, inner_w, card_h, r=10,
                         fill_color=COLOR_LIGHT_BG, stroke_color=COLOR_BORDER, line_width=0.7)
        cx = right_x - 16; cy = y - 17
        c.setFillColor(COLOR_PRIMARY); c.circle(cx, cy, 9.5, stroke=0, fill=1)
        c.setFillColor(COLOR_WHITE); c.setFont(MATH_FONT_BOLD, 9.5)
        c.drawCentredString(cx, cy - 3.2, fa(str(i)))

        ty = y - 12
        for line, lh in zip(q_lines, q_hs):
            y_center = ty - lh / 2
            draw_mixed_line(c, right_x - 34, y_center, line, MATH_FONT_BOLD, 10.2)
            ty -= lh
        ty -= 4

        ans_box_h = ans_h + 10
        draw_rounded_box(c, left_x + 10, ty - ans_box_h, inner_w - 20, ans_box_h, r=6,
                         fill_color=COLOR_GREEN_BG, stroke_color=COLOR_GREEN_BORDER, line_width=0.7)
        ly = ty - 4
        for line, lh in zip(ans_lines, ans_hs):
            y_center = ly - lh / 2
            draw_mixed_line(c, right_x - 18, y_center, line, MATH_FONT_BOLD, 9.8, color=COLOR_GREEN)
            ly -= lh
        ty -= ans_box_h + 6

        if exp_lines:
            c.setFillColor(COLOR_MUTED)
            ly = ty - 4
            for line, lh in zip(exp_lines, exp_hs):
                y_center = ly - lh / 2
                draw_mixed_line(c, right_x - 18, y_center, line, MATH_FONT_REG, 9.2, color=COLOR_MUTED)
                ly -= lh
            ty = ly

        y -= card_h + 12

def create_quiz_pdf(out_path, grade_label, subject_label, chapter_title, questions, school_name="آموزشگاه", difficulty_label=""):
    register_fonts()
    footer_txt = f"{subject_label} | {grade_label} | {chapter_title}"
    c = DesignedCanvas(out_path, pagesize=A4, footer_subject=footer_txt)
    W, H = A4
    y = H - 28
    y = draw_page_header(c, subject_label, grade_label, chapter_title)
    y = draw_info_card(c, y, school_name)
    c.setFillColor(COLOR_MUTED); c.setFont(MATH_FONT_REG, 9)
    extra = f" | سطح: {difficulty_label}" if difficulty_label else ""
    c.drawRightString(W - 40, y - 4, fa(f"توجه: به همه سوال‌ها با دقت پاسخ دهید.{extra}"))
    y -= 22
    for i, q in enumerate(questions, 1):
        y = draw_question_block(c, y, i, q)
    draw_answer_key_page(c, questions, subject_label, grade_label, chapter_title, school_name)
    c.save()
    return out_path

def tg_math_text(text):
    s = normalize_math_text(str(text or ""))
    def repl(m):
        return "\u2066" + to_fa_digits(m.group(0)) + "\u2069"
    s = MATH_TOKEN_PAT.sub(repl, s)
    return to_fa_digits(s)

# ---------------- منوها و مراحل ----------------

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    kb_inline = [[InlineKeyboardButton("ورود به ربات طراحی سوال هوشمند", callback_data="enter")]]
    await update.message.reply_text(
        "🌟 به ربات طراحی سوال هوشمند خوش آمدید\n\n"
        "از منوی پایین صفحه می‌توانید هر زمان بخش مورد نظر را انتخاب کنید.",
        reply_markup=main_menu_keyboard(update.effective_user.id)
    )
    await update.message.reply_text(
        "برای شروع سریع روی دکمه زیر بزنید:",
        reply_markup=InlineKeyboardMarkup(kb_inline)
    )

async def menu_home(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text(
        "🏠 منوی اصلی\nاز دکمه‌های پایین صفحه یکی را انتخاب کنید:",
        reply_markup=main_menu_keyboard(update.effective_user.id)
    )

async def menu_books(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    kb = [[
        InlineKeyboardButton("پایه چهارم دبستان", callback_data="grade:4"),
        InlineKeyboardButton("پایه پنجم دبستان", callback_data="grade:5"),
        InlineKeyboardButton("پایه ششم دبستان", callback_data="grade:6"),
    ]]
    await update.message.reply_text("📚 لطفاً پایه تحصیلی خود را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def menu_page(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    kb = [[
        InlineKeyboardButton("پایه چهارم", callback_data="pgstart:4"),
        InlineKeyboardButton("پایه پنجم", callback_data="pgstart:5"),
        InlineKeyboardButton("پایه ششم", callback_data="pgstart:6"),
    ]]
    await update.message.reply_text("🔢 ابتدا پایه کتاب را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(kb))

async def menu_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    txt = (
        "ℹ️ راهنمای ربات:\n"
        "• 📚 انتخاب کتاب و فصل: پایه، درس و فصل را انتخاب کنید.\n"
        "• 🔢 محتوای یک صفحه خاص: شماره صفحه PDF را وارد کنید.\n"
        "• /start: ریست کامل.\n\n"
        "برای هر فصل یا صفحه می‌توانید:\n"
        "🎮 بازی تعاملی HTML، 📝 آزمون تلگرامی، 📄 دفترچه PDF و 📘 خلاصه HTML بسازید.\n"
        "سوالات شامل تستی، صحیح/غلط، جای خالی، پاسخ کوتاه و ترکیبی در سه سطح آسان، متوسط و دشوار است."
    )
    await update.message.reply_text(txt, reply_markup=main_menu_keyboard(update.effective_user.id))

async def show_home(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    kb = [[InlineKeyboardButton("ورود به ربات طراحی سوال هوشمند", callback_data="enter")]]
    if is_admin(q.from_user.id):
        kb.append([InlineKeyboardButton("🛠 پنل مدیریت", callback_data="admin_panel")])
    await q.edit_message_text(
        "🌟 به ربات طراحی سوال هوشمند خوش آمدید\nبرای شروع روی دکمه زیر بزنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_enter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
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
    q = update.callback_query; await q.answer()
    grade = int(q.data.split(":")[1])
    kb = [
        [InlineKeyboardButton("ریاضی", callback_data=f"subj:math:{grade}")],
        [InlineKeyboardButton("فارسی", callback_data=f"subj:farsi:{grade}")],
        [InlineKeyboardButton("علوم", callback_data=f"subj:science:{grade}")],
        [InlineKeyboardButton("تعلیمات اجتماعی", callback_data=f"subj:social:{grade}")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="enter")],
    ]
    await q.edit_message_text(
        f"{GRADE_NAMES[grade]} انتخاب شد.\nدرس مورد نظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_subject(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str = q.data.split(":")
    grade = int(grade_str)
    subj_label = SUBJECTS[subj_key]["label"]
    await q.edit_message_text(f"در حال آماده‌سازی {subj_label} {GRADE_NAMES[grade]}... ⏳")
    book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
    if not book_id:
        kb = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]]
        await q.edit_message_text("کتاب در کش پیدا نشد.", reply_markup=InlineKeyboardMarkup(kb))
        return
    data = await asyncio.to_thread(get_book_data, book_id)
    chapters = data["chapters"]
    if not chapters:
        kb = [[InlineKeyboardButton("🔙 بازگشت", callback_data=f"grade:{grade}")]]
        await q.edit_message_text("فصلی پیدا نشد.", reply_markup=InlineKeyboardMarkup(kb))
        return
    kb = [[InlineKeyboardButton(ch["title"], callback_data=f"ch:{subj_key}:{grade}:{i}")] for i, ch in enumerate(chapters)]
    kb.append([InlineKeyboardButton("🔙 بازگشت به درس‌ها", callback_data=f"grade:{grade}")])
    await q.edit_message_text(
        f"کتاب {subj_label} {GRADE_NAMES[grade]}\nفصل مورد نظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

def build_mode_keyboard(subj_key, grade, ref):
    kb = [
        [InlineKeyboardButton("🎮 بازی تعاملی HTML", callback_data=f"mode:game:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("📝 آزمون تعاملی در تلگرام", callback_data=f"mode:tg:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("📄 ساخت دفترچه PDF", callback_data=f"mode:pdf:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("📘 خلاصه HTML تعاملی", callback_data=f"mode:sum:{subj_key}:{grade}:{ref}")],
    ]
    return InlineKeyboardMarkup(kb)

async def on_chapter(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str, idx_str = q.data.split(":")
    grade = int(grade_str); idx = int(idx_str)
    ref = f"c{idx}"
    kb = build_mode_keyboard(subj_key, grade, ref)
    kb.inline_keyboard.append([InlineKeyboardButton("🔙 بازگشت به فصل‌ها", callback_data=f"subj:{subj_key}:{grade}")])
    await q.edit_message_text("چه نوع محتوایی می‌خواهید؟", reply_markup=kb)

async def on_mode_choice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, mode, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str)

    if mode == "sum":
        await q.edit_message_text("در حال آماده‌سازی خلاصه HTML... ⏳")
        await send_summary_by_ref(update, ctx, grade, subj_key, ref)
        return

    title_map = {"game": "🎮 بازی تعاملی HTML", "tg": "📝 آزمون تلگرامی", "pdf": "📄 دفترچه PDF"}
    kb = [
        [
            InlineKeyboardButton("🟢 آسان", callback_data=f"diff:e:{mode}:{subj_key}:{grade}:{ref}"),
            InlineKeyboardButton("🟡 متوسط", callback_data=f"diff:m:{mode}:{subj_key}:{grade}:{ref}"),
            InlineKeyboardButton("🔴 دشوار", callback_data=f"diff:h:{mode}:{subj_key}:{grade}:{ref}"),
        ],
        [InlineKeyboardButton("🔙 بازگشت", callback_data=f"ch:{subj_key}:{grade}:{ref[1:]}")],
    ]
    await q.edit_message_text(
        f"{title_map.get(mode, mode)}\nسطح دشواری را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_difficulty_choice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str)

    kb = [
        [InlineKeyboardButton("تستی (چهارگزینه‌ای)", callback_data=f"qt:mcq:{diff}:{mode}:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("صحیح / غلط", callback_data=f"qt:tf:{diff}:{mode}:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("جای خالی", callback_data=f"qt:blank:{diff}:{mode}:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("پاسخ کوتاه", callback_data=f"qt:short:{diff}:{mode}:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("🧩 ترکیبی (همه انواع)", callback_data=f"qt:mix:{diff}:{mode}:{subj_key}:{grade}:{ref}")],
        [InlineKeyboardButton("🔙 بازگشت به سطح", callback_data=f"mode:{mode}:{subj_key}:{grade}:{ref}")],
    ]
    await q.edit_message_text(
        f"سطح: {DIFF_LABELS.get(diff, diff)}\nنوع سوال را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_qtype_choice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, qt, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    grade = int(grade_str)

    if mode == "game":
        counts = [5, 8]
    else:
        counts = [5, 10, 15]

    row = []
    for n in counts:
        row.append(InlineKeyboardButton(f"{to_fa_digits(n)} سوال", callback_data=f"qn:{n}:{qt}:{diff}:{mode}:{subj_key}:{grade}:{ref}"))
    kb = [row, [InlineKeyboardButton("🔙 بازگشت به نوع سوال", callback_data=f"diff:{diff}:{mode}:{subj_key}:{grade}:{ref}")]]
    await q.edit_message_text(
        f"سطح: {DIFF_LABELS.get(diff, diff)} | نوع: {QTYPE_LABELS.get(qt, qt)}\nتعداد سوال را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_qnum_final(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, n_str, qt, diff, mode, subj_key, grade_str, ref = q.data.split(":")
    n = int(n_str); grade = int(grade_str)
    subj_label = SUBJECTS[subj_key]["label"]

    await q.edit_message_text(
        f"در حال ساخت {to_fa_digits(n)} سوال ({QTYPE_LABELS.get(qt, qt)} — {DIFF_LABELS.get(diff, diff)})... ⏳"
    )
    try:
        content = await asyncio.to_thread(get_ref_content, subj_key, grade, ref)
        questions = await asyncio.to_thread(
            generate_questions_mixed, grade, subj_label, content["title"], content["text"], n, diff, qt
        )
    except Exception as e:
        await q.edit_message_text(f"خطا در تولید سوال: {str(e)[:120]}")
        return
    if not questions:
        await q.edit_message_text("سوالی تولید نشد. دوباره تلاش کنید.")
        return

    if mode == "pdf":
        await q.edit_message_text("در حال صفحه‌آرایی حرفه‌ای و ساخت فایل PDF... ⏳")
        try:
            pdf_out = f"cache/quiz_{update.effective_chat.id}.pdf"
            await asyncio.to_thread(
                create_quiz_pdf, pdf_out,
                GRADE_NAMES[grade], subj_label, content["title"], questions,
                RUNTIME_SETTINGS["school_name"], DIFF_LABELS.get(diff, "")
            )
        except Exception as e:
            await q.edit_message_text(f"خطا در ساخت PDF: {e}")
            return
        await q.edit_message_text(f"✅ {to_fa_digits(len(questions))} سوال طراحی شد و PDF آماده است.")
        with open(pdf_out, "rb") as f:
            await update.effective_chat.send_document(
                document=f,
                filename=f"quiz_{GRADE_NAMES[grade]}_{subj_label}_{diff}.pdf",
                caption=f"📚 {subj_label} - {GRADE_NAMES[grade]}\n📖 {content['title']}\n🎯 {DIFF_LABELS.get(diff, '')} | {QTYPE_LABELS.get(qt, qt)}"
            )
    elif mode == "game":
        await q.edit_message_text("در حال ساخت بازی تعاملی HTML... ⏳")
        try:
            safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", content["title"])[:35]
            html_out = f"cache/game_{update.effective_chat.id}_{safe_name}.html"
            await asyncio.to_thread(
                create_game_html, html_out,
                GRADE_NAMES[grade], subj_label, content["title"], diff, questions
            )
        except Exception as e:
            await q.edit_message_text(f"خطا در ساخت بازی HTML: {e}")
            return
        await q.edit_message_text("✅ بازی تعاملی HTML آماده شد.")
        with open(html_out, "rb") as f:
            await update.effective_chat.send_document(
                document=f,
                filename=f"بازی_{subj_label}_{content['title'][:20]}.html",
                caption=(
                    f"🎮 بازی تعاملی {subj_label} - {GRADE_NAMES[grade]}\n"
                    f"📖 {content['title']}\n"
                    f"🎯 سطح: {DIFF_LABELS.get(diff, '')} | نوع: {QTYPE_LABELS.get(qt, qt)} | {to_fa_digits(len(questions))} سوال\n"
                    "فایل را در مرورگر گوشی باز کنید و بازی کنید!"
                )
            )
    else:
        # mode == tg
        ctx.user_data["iq"] = {
            "qs": questions,
            "idx": 0,
            "score": 0,
            "title": content["title"],
            "subj_key": subj_key,
            "grade": grade,
            "diff": diff,
        }
        await q.edit_message_text("✅ آماده شد! آزمون شروع می‌شود...")
        await send_iq_question(update, ctx)

# ---------------- آزمون تعاملی در تلگرام ----------------

def build_iq_question_kb(questions, q_idx):
    q = questions[q_idx]
    qtype = q.get("type", "mcq")
    if qtype == "mcq":
        opts = q["options"]
        labels = [(o[:22] + "…") if len(o) > 23 else o for o in opts]
        return InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"الف) {labels[0]}", callback_data=f"ans:{q_idx}:0"),
                InlineKeyboardButton(f"ب) {labels[1]}", callback_data=f"ans:{q_idx}:1"),
            ],
            [
                InlineKeyboardButton(f"ج) {labels[2]}", callback_data=f"ans:{q_idx}:2"),
                InlineKeyboardButton(f"د) {labels[3]}", callback_data=f"ans:{q_idx}:3"),
            ],
        ])
    elif qtype == "tf":
        return InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ صحیح", callback_data=f"ans:{q_idx}:0"),
            InlineKeyboardButton("❌ غلط", callback_data=f"ans:{q_idx}:1"),
        ]])
    else:
        return InlineKeyboardMarkup([[
            InlineKeyboardButton("💡 مشاهده پاسخ و خودارزیابی", callback_data=f"rev:{q_idx}"),
        ]])

async def send_iq_question(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    sess = ctx.user_data.get("iq")
    if not sess:
        return
    idx = sess["idx"]; qs = sess["qs"]
    if idx >= len(qs):
        score = sess["score"]; total = len(qs)
        diff = DIFF_LABELS.get(sess.get("diff", "m"), "")
        await update.effective_chat.send_message(
            f"🎉 پایان آزمون!\nسطح: {diff}\nامتیاز شما: {to_fa_digits(score)} از {to_fa_digits(total)}"
        )
        ctx.user_data.pop("iq", None)
        ctx.user_data.pop("awaiting_tg_answer", None)
        return
    q = qs[idx]
    qtype = q.get("type", "mcq")
    type_tag = TYPE_TAG_LABELS.get(qtype, "")
    txt = f"❓ سوال {to_fa_digits(idx+1)} از {to_fa_digits(len(qs))} ({type_tag})\n\n{tg_math_text(q['q'])}"
    if qtype in ("blank", "short"):
        txt += "\n\n✍️ پاسخ خود را بنویسید یا روی دکمهٔ مشاهدهٔ پاسخ بزنید."
        ctx.user_data["awaiting_tg_answer"] = {"q_idx": idx}
    else:
        ctx.user_data.pop("awaiting_tg_answer", None)
    kb = build_iq_question_kb(qs, idx)
    if update.callback_query:
        await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else:
        await update.effective_chat.send_message(txt, reply_markup=kb)

def norm_answer_text(s: str) -> str:
    s = to_ascii_digits(str(s or "")).lower()
    s = s.replace("ي", "ی").replace("ك", "ک")
    s = re.sub(r"[\s\u200c،,.;؛!؟?\"'()\[\]{}]+", "", s)
    return s

async def on_iq_answer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, q_idx_str, opt_str = q.data.split(":")
    q_idx = int(q_idx_str); opt = int(opt_str)
    sess = ctx.user_data.get("iq")
    if not sess:
        await q.edit_message_text("آزمون منقضی شده است.")
        return
    qs = sess["qs"]
    if q_idx >= len(qs):
        return
    item = qs[q_idx]
    correct = item["answer"]
    if item["type"] == "tf":
        chosen_txt = "صحیح" if opt == 0 else "غلط"
        correct_txt = "صحیح" if correct == 0 else "غلط"
    else:
        chosen_txt = item["options"][opt]
        correct_txt = item["options"][correct]

    if opt == correct:
        sess["score"] += 1
        res = "✅ آفرین! درست بود."
    else:
        res = f"❌ اشتباه بود. جواب درست: {tg_math_text(correct_txt)}"
    explain = item.get("explain", "")
    txt = f"سوال {to_fa_digits(q_idx+1)}: {tg_math_text(item['q'])}\n\nانتخاب شما: {tg_math_text(chosen_txt)}\n\n{res}"
    if explain:
        txt += f"\n💡 {tg_math_text(explain)}"
    kb = [[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{q_idx+1}")]]
    await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb))

async def on_iq_reveal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, q_idx_str = q.data.split(":")
    q_idx = int(q_idx_str)
    sess = ctx.user_data.get("iq")
    if not sess:
        await q.edit_message_text("آزمون منقضی شده است.")
        return
    qs = sess["qs"]
    item = qs[q_idx]
    explain = item.get("explain", "")
    txt = f"سوال {to_fa_digits(q_idx+1)}: {tg_math_text(item['q'])}\n\n✅ پاسخ نمونه: {tg_math_text(item['answer'])}"
    if explain:
        txt += f"\n💡 {tg_math_text(explain)}"
    txt += "\n\nآیا پاسخ شما درست بود؟"
    kb = [[
        InlineKeyboardButton("✅ درست زدم", callback_data=f"self:{q_idx}:1"),
        InlineKeyboardButton("❌ غلط زدم", callback_data=f"self:{q_idx}:0"),
    ]]
    await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb))

async def on_iq_self(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, q_idx_str, ok_str = q.data.split(":")
    q_idx = int(q_idx_str); ok = ok_str == "1"
    sess = ctx.user_data.get("iq")
    if not sess:
        await q.edit_message_text("آزمون منقضی شده است.")
        return
    if ok:
        sess["score"] += 1
    kb = [[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{q_idx+1}")]]
    await q.edit_message_text("ثبت شد. ✅" if ok else "اشکالی ندارد، در مرور بعدی یاد می‌گیری. 💪", reply_markup=InlineKeyboardMarkup(kb))

async def on_iq_next(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, next_idx_str = q.data.split(":")
    next_idx = int(next_idx_str)
    sess = ctx.user_data.get("iq")
    if not sess:
        await q.edit_message_text("آزمون منقضی شده است.")
        return
    sess["idx"] = next_idx
    await send_iq_question(update, ctx)

# ---------------- خلاصه HTML ----------------

async def send_summary_by_ref(update: Update, ctx: ContextTypes.DEFAULT_TYPE, grade, subj_key, ref):
    try:
        content = await asyncio.to_thread(get_ref_content, subj_key, grade, ref)
    except Exception as e:
        await update.effective_chat.send_message(f"خطا: {str(e)[:120]}")
        return
    title = content["title"]
    text = content["text"]
    await update.effective_chat.send_message("در حال آماده‌سازی خلاصه و ساخت فایل HTML تعاملی... ⏳")
    try:
        data = await asyncio.to_thread(generate_summary_data, grade, SUBJECTS[subj_key]["label"], title, text)
    except Exception as e:
        await update.effective_chat.send_message(f"خطا در خلاصه: {str(e)[:120]}")
        return
    summary_txt = data.get("summary", "").strip()
    if summary_txt:
        await update.effective_chat.send_message(f"📝 خلاصه «{title}»:\n\n{tg_math_text(summary_txt)[:3500]}")
    safe_name = re.sub(r"[^\w\u0600-\u06FF]+", "_", title)[:40]
    html_out = f"cache/summary_{update.effective_chat.id}_{safe_name}.html"
    try:
        await asyncio.to_thread(
            create_summary_html, html_out,
            GRADE_NAMES[grade], SUBJECTS[subj_key]["label"], title, data,
        )
    except Exception as e:
        await update.effective_chat.send_message(f"خطا در ساخت HTML: {str(e)[:120]}")
        return
    with open(html_out, "rb") as f:
        await update.effective_chat.send_document(
            document=f,
            filename=f"خلاصه_{SUBJECTS[subj_key]['label']}_{title[:25]}.html",
            caption=(
                f"📘 {SUBJECTS[subj_key]['label']} - {GRADE_NAMES[grade]}\n"
                f"📖 {title}\n"
                "فایل HTML تعاملی است؛ در مرورگر گوشی باز کنید و روی هر سوال بزنید."
            )
        )

# ---------------- صفحه خاص ----------------

async def on_pgstart(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    grade = int(q.data.split(":")[1])
    kb = [
        [InlineKeyboardButton("ریاضی", callback_data=f"pgsubj:math:{grade}")],
        [InlineKeyboardButton("فارسی", callback_data=f"pgsubj:farsi:{grade}")],
        [InlineKeyboardButton("علوم", callback_data=f"pgsubj:science:{grade}")],
        [InlineKeyboardButton("تعلیمات اجتماعی", callback_data=f"pgsubj:social:{grade}")],
    ]
    await q.edit_message_text(
        f"{GRADE_NAMES[grade]} انتخاب شد.\nدرس کتاب را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def on_pgsubj(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    _, subj_key, grade_str = q.data.split(":")
    grade = int(grade_str)
    ctx.user_data["awaiting_page"] = {"subj_key": subj_key, "grade": grade}
    await q.edit_message_text(
        "🔢 شماره صفحه فایل PDF را بفرستید (مثلاً 25).\n"
        "برای لغو، از منوی پایین «🏠 منوی اصلی» را بزنید."
    )

def normalize_digits(s):
    return to_ascii_digits(s)

async def on_page_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    info = ctx.user_data["awaiting_page"]
    txt = normalize_digits(update.message.text.strip())
    if not txt.isdigit():
        await update.message.reply_text("لطفاً فقط شماره صفحه را به عدد بفرستید (یا 🏠 منوی اصلی را بزنید).")
        return
    page_num = int(txt)
    subj_key = info["subj_key"]; grade = info["grade"]
    ctx.user_data["awaiting_page"] = None
    book_id = await asyncio.to_thread(find_book_id, grade, subj_key)
    if not book_id:
        await update.message.reply_text("کتاب پیدا نشد.")
        return
    data = await asyncio.to_thread(get_book_data, book_id)
    pages = data.get("pages", [])
    if not pages:
        await update.message.reply_text("اطلاعات صفحه‌ها در کش نیست. کش را دوباره بسازید.")
        return
    if page_num < 1 or page_num > len(pages):
        await update.message.reply_text(f"شماره صفحه باید بین ۱ و {len(pages)} باشد.")
        return
    page_text = pages[page_num - 1]
    if len(page_text) < 60:
        await update.message.reply_text("این صفحه متن کافی ندارد. صفحه دیگری امتحان کنید.")
        return
    ref = f"p{page_num}"
    kb = build_mode_keyboard(subj_key, grade, ref)
    await update.message.reply_text(
        f"صفحه {to_fa_digits(page_num)} انتخاب شد. چه محتوایی بسازیم؟",
        reply_markup=kb
    )

# ---------------- ادمین ----------------

async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ این دستور فقط برای مدیر است.")
        return
    kb = [
        [InlineKeyboardButton("📊 وضعیت ربات", callback_data="admin_status")],
        [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")],
        [InlineKeyboardButton("🔄 به‌روزرسانی کش", callback_data="admin_cache")],
    ]
    await update.message.reply_text(
        f"🛠 پنل مدیریت\nنام آموزشگاه: {RUNTIME_SETTINGS['school_name']}",
        reply_markup=InlineKeyboardMarkup(kb)
    )

async def admin_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if not is_admin(q.from_user.id):
        await q.edit_message_text("⛔ دسترسی ندارید.")
        return
    kb_back = [[InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")]]
    if q.data == "admin_panel":
        kb = [
            [InlineKeyboardButton("📊 وضعیت ربات", callback_data="admin_status")],
            [InlineKeyboardButton("🏫 تغییر نام آموزشگاه", callback_data="admin_school")],
            [InlineKeyboardButton("🔄 به‌روزرسانی کش", callback_data="admin_cache")],
        ]
        await q.edit_message_text("🛠 پنل مدیریت", reply_markup=InlineKeyboardMarkup(kb))
    elif q.data == "admin_status":
        books = load_books_index(); chapters = load_precomputed_chapters()
        txt = (
            "📊 وضعیت:\n"
            f"• کتاب‌ها در کش: {len(books)}\n"
            f"• کتاب‌های دارای فصل: {len(chapters)}\n"
            f"• نام آموزشگاه: {RUNTIME_SETTINGS['school_name']}\n"
            f"• پشتیبان Groq: {'فعال ✅' if GROQ_KEY else 'غیرفعال ❌'}"
        )
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_school":
        ctx.user_data["awaiting_school"] = True
        await q.edit_message_text("نام جدید آموزشگاه را بفرستید:", reply_markup=InlineKeyboardMarkup(kb_back))
    elif q.data == "admin_cache":
        if not GH_TOKEN:
            await q.edit_message_text("Secret به نام GH_TOKEN تنظیم نشده است.", reply_markup=InlineKeyboardMarkup(kb_back))
            return
        ok, msg = await asyncio.to_thread(trigger_github_cache_workflow)
        await q.edit_message_text(("✅ " if ok else "❌ ") + msg, reply_markup=InlineKeyboardMarkup(kb_back))

def trigger_github_cache_workflow():
    try:
        url = f"https://api.github.com/repos/{GH_REPO}/actions/workflows/build_cache.yml/dispatches"
        headers = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
        r = requests.post(url, headers=headers, json={"ref": "main"}, timeout=30)
        if r.status_code == 204:
            return True, "درخواست به‌روزرسانی کش ارسال شد."
        return False, f"خطا ({r.status_code}): {r.text[:200]}"
    except Exception as e:
        return False, f"خطا: {e}"

# ---------------- مسیریاب متن ----------------

async def on_text_general(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()

    if "منوی اصلی" in text:
        ctx.user_data.pop("awaiting_tg_answer", None)
        await menu_home(update, ctx); return
    if "انتخاب کتاب" in text:
        ctx.user_data.pop("awaiting_tg_answer", None)
        await menu_books(update, ctx); return
    if "صفحه خاص" in text:
        ctx.user_data.pop("awaiting_tg_answer", None)
        await menu_page(update, ctx); return
    if "راهنما" in text:
        await menu_help(update, ctx); return
    if "پنل مدیریت" in text:
        await admin_cmd(update, ctx); return

    if ctx.user_data.get("awaiting_page"):
        await on_page_text(update, ctx); return

    # پاسخ متنی برای آزمون تلگرامی (جای خالی یا پاسخ کوتاه)
    if ctx.user_data.get("awaiting_tg_answer") and ctx.user_data.get("iq"):
        sess = ctx.user_data["iq"]
        info = ctx.user_data["awaiting_tg_answer"]
        idx = info["q_idx"]
        qs = sess["qs"]
        if idx >= len(qs):
            return
        item = qs[idx]
        user_ans = text
        expected = item.get("answer", "")
        is_ok = norm_answer_text(user_ans) == norm_answer_text(expected) or (
            len(norm_answer_text(expected)) >= 2 and norm_answer_text(expected) in norm_answer_text(user_ans)
        )
        if is_ok:
            sess["score"] += 1
            res = "✅ آفرین! پاسخ شما درست بود."
        else:
            res = f"❌ پاسخ درست: {tg_math_text(expected)}"
        explain = item.get("explain", "")
        msg = f"پاسخ شما: {tg_math_text(user_ans)}\n\n{res}"
        if explain:
            msg += f"\n💡 {tg_math_text(explain)}"
        ctx.user_data.pop("awaiting_tg_answer", None)
        kb = [[InlineKeyboardButton("سوال بعدی ➡️", callback_data=f"iqnext:{idx+1}")]]
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(kb))
        return

    if ctx.user_data.get("awaiting_school"):
        if not is_admin(update.effective_user.id):
            return
        new_name = text[:60]
        if new_name:
            RUNTIME_SETTINGS["school_name"] = new_name
            await update.message.reply_text(f"✅ نام آموزشگاه به «{new_name}» تغییر یافت.")
        else:
            await update.message.reply_text("نام نامعتبر است.")
        ctx.user_data["awaiting_school"] = False
        return

    await update.message.reply_text(
        "لطفاً از دکمه‌های منوی پایین صفحه استفاده کنید یا /start را بزنید.",
        reply_markup=main_menu_keyboard(update.effective_user.id)
    )

async def error_handler(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    print("Error:", ctx.error)
    try:
        if isinstance(update, Update) and update.callback_query:
            await update.callback_query.answer("خطایی رخ داد. لطفاً دوباره تلاش کنید.", show_alert=False)
    except Exception:
        pass

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_error_handler(error_handler)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(show_home, pattern=r"^home$"))
    app.add_handler(CallbackQueryHandler(on_enter, pattern=r"^enter$"))
    app.add_handler(CallbackQueryHandler(on_grade, pattern=r"^grade:"))
    app.add_handler(CallbackQueryHandler(on_subject, pattern=r"^subj:"))
    app.add_handler(CallbackQueryHandler(on_chapter, pattern=r"^ch:"))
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
    app.add_handler(CallbackQueryHandler(admin_panel_cb, pattern=r"^admin_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text_general))
    app.run_polling()

if __name__ == "__main__":
    main()
