import os
import re
import json
import gzip
import time
import requests
import fitz
from bs4 import BeautifulSoup
from urllib.parse import urljoin, quote

BASE = "http://www.chap.sch.ir"
PRIMARY_URL = BASE + quote("/category/دوره/دوره-آموزش-ابتدایی")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
}

os.makedirs("data", exist_ok=True)
os.makedirs("cache", exist_ok=True)

GRADES = [1, 2, 3, 4, 5, 6]

GRADE_KEYWORDS = {
    1: ["اول", "(اول)", "پایه اول", "اول دبستان", "اول ابتدایی"],
    2: ["دوم", "(دوم)", "پایه دوم", "دوم دبستان", "دوم ابتدایی"],
    3: ["سوم", "(سوم)", "پایه سوم", "سوم دبستان", "سوم ابتدایی"],
    4: ["چهارم", "(چهارم)", "پایه چهارم"],
    5: ["پنجم", "(پنجم)", "پایه پنجم"],
    6: ["ششم", "(ششم)", "پایه ششم"],
}

SUBJECTS = {
    "math": {"label": "ریاضی", "keywords": ["ریاضی"]},
    "farsi": {"label": "فارسی", "keywords": ["فارسی"]},
    "science": {"label": "علوم", "keywords": ["علوم", "علوم تجربی"]},
    "social": {"label": "تعلیمات اجتماعی", "keywords": ["مطالعات اجتماعی", "تعلیمات اجتماعی", "اجتماعی", "مدنی"]},
}

BAD_WORDS = ["راهنمای معلم", "کتاب کار", "کار و تمرین", "پاسخ", "تمرین", "آزمون", "نگارش"]

FA_NUM_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

ORDINAL_MAP = {
    "اول": "1", "یک": "1", "دوم": "2", "دو": "2", "سوم": "3", "سه": "3",
    "چهارم": "4", "چهار": "4", "پنجم": "5", "پنج": "5", "ششم": "6", "شش": "6",
    "هفتم": "7", "هفت": "7", "هشتم": "8", "هشت": "8", "نهم": "9", "نه": "9",
    "دهم": "10", "ده": "10", "یازدهم": "11", "یازده": "11", "دوازدهم": "12", "دوازده": "12",
}

def norm_fa(s: str) -> str:
    if not s:
        return ""
    return (
        s.replace("ي", "ی").replace("ك", "ک")
         .replace("\u200c", " ")
         .translate(FA_NUM_MAP)
    )

def norm_compact(s: str) -> str:
    s = norm_fa(s)
    s = re.sub(r"[\s\-:،,.؛;()\[\]{}«»\"'!؟?]+", "", s)
    return s

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r

def scrape_catalog():
    books = []
    seen = set()
    for page in range(0, 10):
        url = PRIMARY_URL if page == 0 else f"{PRIMARY_URL}?page={page}"
        try:
            r = fetch(url)
        except Exception as e:
            print("خطا در کاتالوگ:", e)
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
            books.append({"id": bid, "title": title[:90], "text": norm_fa(title + " " + card_text)[:300]})
            found += 1
        if found == 0:
            break
    print("تعداد کتاب‌های کاتالوگ:", len(books))
    return books

def pick_book(books, grade, subject_key):
    grade_kws = [norm_fa(x) for x in GRADE_KEYWORDS.get(grade, [])]
    subj_kws = [norm_fa(x) for x in SUBJECTS[subject_key]["keywords"]]

    def base_filter(strict_bad=True):
        res = []
        for b in books:
            full = norm_fa(b["title"] + " " + b["text"])
            if not any(gk in full for gk in grade_kws):
                continue
            if not any(sk in full for sk in subj_kws):
                continue
            if subject_key == "farsi" and "نگارش" in full:
                continue
            if strict_bad and ("کتاب کار" in full or "راهنمای معلم" in full or "کار و تمرین" in full):
                continue
            res.append(b)
        return res

    candidates = base_filter(True)
    if not candidates:
        candidates = base_filter(False)
    if not candidates:
        print("   ⚠️ برای", grade, subject_key, "کتاب پیدا نشد. نمونه‌های هم‌پایه:")
        for b in books:
            full = norm_fa(b["title"] + " " + b["text"])
            if any(gk in full for gk in grade_kws):
                print("      -", b["title"])
        return None

    def score(b):
        full = norm_fa(b["title"] + " " + b["text"])
        s = len(b["title"])
        if "کتاب دانش" in full or "دانش‌آموز" in full:
            s -= 100
        if any(bad in full for bad in BAD_WORDS):
            s += 50
        return s

    candidates.sort(key=score)
    return candidates[0]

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
    path = f"cache/{book_id}.pdf"
    if os.path.exists(path) and os.path.getsize(path) > 100000:
        return path
    pdf_url = get_pdf_url(book_id)
    if not pdf_url:
        raise Exception("لینک PDF پیدا نشد")
    r = requests.get(pdf_url, headers={**HEADERS, "Referer": f"{BASE}/books/{book_id}"}, timeout=180)
    r.raise_for_status()
    with open(path, "wb") as f:
        f.write(r.content)
    return path

def load_titles_config():
    path = "data/titles.json"
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print("خطا در خواندن titles.json:", e)
    return {}

# ---------------- استخراج عنوان‌ها ----------------

def is_toc_page(ptxt: str) -> bool:
    lines = [l.strip() for l in ptxt.splitlines() if l.strip()]
    if len(lines) < 5:
        return False
    hits = sum(1 for l in lines[:25] if re.search(r"(?:فصل|درس|بخش|واحد)\s*[0-9۰-۹一二三...]", l))
    return hits >= 3 and len(ptxt) < 1800

def extract_chapter_number(title: str):
    t = norm_fa(title)
    m = re.search(r"(?:فصل|درس|بخش|واحد)\s*([0-9]+)", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:فصل|درس|بخش|واحد)\s*(\S+)", t)
    if m:
        w = m.group(1).strip(":.- ")
        if w in ORDINAL_MAP:
            return int(ORDINAL_MAP[w])
    return None

def title_search_terms(title: str):
    t = norm_fa(title)
    clean = re.sub(r"^(?:فصل|درس|بخش|واحد)\s*[0-9一二三四五六七八九十اولدومسومچهارمپنجمششمعنوان]+\s*[:.\-]?\s*", "", t).strip()
    terms = []
    for s in (t, clean):
        if s and len(s) >= 2:
            terms.append(s)
    if clean:
        parts = clean.split()
        if len(parts) >= 2:
            terms.append(" ".join(parts[:2]))
        if len(parts) >= 3:
            terms.append(" ".join(parts[-2:]))
    # حذف تکراری
    out = []
    seen = set()
    for x in terms:
        c = norm_compact(x)
        if len(c) >= 3 and c not in seen:
            seen.add(c)
            out.append(c)
    return out

def find_page_by_number(page_texts_norm, num, min_idx):
    if num is None:
        return None
    num_str = str(num)
    pats = [
        re.compile(rf"(?:فصل|درس|بخش|واحد)\s*{num_str}\b"),
    ]
    for w, d in ORDINAL_MAP.items():
        if d == num_str:
            pats.append(re.compile(rf"(?:فصل|درس|بخش|واحد)\s*{re.escape(w)}\b"))
    for idx in range(min_idx, len(page_texts_norm)):
        ptxt = page_texts_norm[idx]
        if is_toc_page(ptxt):
            continue
        head = "\n".join(ptxt.splitlines()[:25])
        for p in pats:
            if p.search(head):
                return idx
    return None

def find_page_for_title(page_texts_norm, item, min_page_idx=0):
    if isinstance(item, dict):
        if isinstance(item.get("page"), int) and item["page"] > 0:
            return item["page"] - 1
        title = item.get("title", "")
        search = item.get("search") or title
    else:
        title = str(item)
        search = title

    terms = title_search_terms(search)

    # ۱) جستجو در ۲۵ خط اول صفحه
    for idx in range(min_page_idx, len(page_texts_norm)):
        ptxt = page_texts_norm[idx]
        if is_toc_page(ptxt):
            continue
        head_area = norm_compact("\n".join(ptxt.splitlines()[:25]))
        if any(term in head_area for term in terms):
            return idx

    # ۲) جستجو در کل صفحه
    for idx in range(min_page_idx, len(page_texts_norm)):
        ptxt = page_texts_norm[idx]
        if is_toc_page(ptxt):
            continue
        full_area = norm_compact(ptxt)
        if any(term in full_area for term in terms):
            return idx

    # ۳) جستجو بر اساس شماره فصل/درس
    num = extract_chapter_number(title)
    pg = find_page_by_number(page_texts_norm, num, min_page_idx)
    if pg is not None:
        return pg

    # ۴) اگر از min_page_idx به بعد پیدا نشد، کل کتاب از ابتدا (به جز فهرست)
    for idx in range(0, len(page_texts_norm)):
        ptxt = page_texts_norm[idx]
        if is_toc_page(ptxt):
            continue
        head_area = norm_compact("\n".join(ptxt.splitlines()[:25]))
        if any(term in head_area for term in terms):
            return idx

    return None

def find_chapters_by_titles(page_texts_norm, titles_list):
    """
    ترتیب را دقیقاً حفظ می‌کند. اگر صفحه‌ای پیدا نشد، page=None می‌گذارد
    تا بعداً بین دو فصل مجاور تخمین زده شود (نه اینکه حذف شود).
    """
    results = []
    last_page = 0
    for item in titles_list:
        title = item.get("title") if isinstance(item, dict) else str(item)
        pg = find_page_for_title(page_texts_norm, item, min_page_idx=max(0, last_page))
        if pg is None:
            # تلاش دوم: از ابتدا اما نه قبل از last_page - 5
            pg = find_page_for_title(page_texts_norm, item, min_page_idx=max(0, last_page - 5))
        if pg is not None and pg >= last_page:
            results.append({"page": pg, "title": title, "found": True})
            last_page = pg
        else:
            results.append({"page": None, "title": title, "found": False})

    # تخمین صفحه برای موارد پیدا نشده
    n = len(results)
    for i, r in enumerate(results):
        if r["found"]:
            continue
        prev_page = None
        for j in range(i - 1, -1, -1):
            if results[j]["found"]:
                prev_page = results[j]["page"]
                break
        next_page = None
        for j in range(i + 1, n):
            if results[j]["found"]:
                next_page = results[j]["page"]
                break
        if prev_page is not None and next_page is not None:
            r["page"] = (prev_page + next_page) // 2
        elif prev_page is not None:
            r["page"] = prev_page + 1
        elif next_page is not None:
            r["page"] = max(0, next_page - 1)
        else:
            r["page"] = 0
        r["found"] = True
        print(f"   ⚠️ عنوان «{r['title']}» با جستجو پیدا نشد؛ صفحه تخمینی {r['page']+1}")

    out = []
    last = 0
    for r in results:
        pg = max(r["page"], last)
        out.append({"page": pg, "title": r["title"]})
        last = pg
    return out

# ---------------- پشتیبان‌ها ----------------

HEAD_RE = re.compile(
    r"(?:فصل|درس|بخش|واحد)\s*[:.\-]?\s*"
    r"(?:[0-9]{1,2}|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم|یازدهم|دوازدهم|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده|یازده|دوازده)"
    r"(?:\s*[:.\-]?\s*[^\n]{0,45})?"
)

def clean_line(ln: str) -> str:
    return re.sub(r"\s+", " ", ln).strip()

def extract_chapters_from_outline(doc):
    try:
        toc = doc.get_toc(simple=True)
    except Exception:
        toc = []
    chapters = []
    for lvl, title, page in toc:
        if not title or not isinstance(page, int):
            continue
        t = clean_line(norm_fa(title))
        if len(t) < 3:
            continue
        if any(k in t for k in ("فهرست", "مقدمه", "پیشگفتار", "ضمیمه")):
            continue
        chapters.append({"page": max(0, page - 1), "title": t[:60]})
    seen = set()
    out = []
    for ch in chapters:
        if ch["page"] in seen:
            continue
        seen.add(ch["page"])
        out.append(ch)
    return out

def extract_chapters_by_regex(page_texts_norm):
    found = []
    for i, ptxt in enumerate(page_texts_norm):
        lines = [clean_line(l) for l in ptxt.splitlines() if clean_line(l)]
        if not lines:
            continue
        page_head_hits = sum(1 for l in lines[:15] if HEAD_RE.search(l))
        if page_head_hits >= 3 and len(ptxt) < 1500:
            continue
        for l in lines[:12]:
            m = HEAD_RE.search(l)
            if m:
                title = clean_line(m.group(0))
                if len(title) >= 5:
                    found.append((i, title[:60]))
                break
    chapters = []
    seen = set()
    for i, title in found:
        key = (title, i // 2)
        if key in seen:
            continue
        seen.add(key)
        chapters.append({"page": i, "title": title})
    return chapters

def build_chapters_from_pages(pages_raw, chapters_meta):
    final_chapters = []
    total = len(pages_raw)
    for idx, ch in enumerate(chapters_meta):
        start = ch["page"]
        next_start = chapters_meta[idx + 1]["page"] if idx + 1 < len(chapters_meta) else total
        end = max(next_start, start + 1)
        if end > total:
            end = total
        if start >= total:
            continue
        txt = "\n".join(pages_raw[start:end]).strip()
        if len(txt) > 80:
            final_chapters.append({"title": ch["title"], "text": txt})
    return final_chapters

def extract_book_data(pdf_path, titles_list=None):
    doc = fitz.open(pdf_path)
    raw_pages = [page.get_text("text") or "" for page in doc]
    norm_pages = [norm_fa(p) for p in raw_pages]

    chapters_meta = []

    if titles_list:
        chapters_meta = find_chapters_by_titles(norm_pages, titles_list)
        found_count = sum(1 for c in chapters_meta)
        print(f"   🔎 با titles.json: {len(chapters_meta)} عنوان پردازش شد")

    if not chapters_meta or len(chapters_meta) < 2:
        outline_ch = extract_chapters_from_outline(doc)
        if len(outline_ch) >= 2:
            print(f"   📑 از بوک‌مارک PDF: {len(outline_ch)} بخش")
            chapters_meta = outline_ch

    if not chapters_meta or len(chapters_meta) < 2:
        regex_ch = extract_chapters_by_regex(norm_pages)
        if len(regex_ch) >= 2:
            print(f"   🔠 از الگوی متن: {len(regex_ch)} بخش")
            chapters_meta = regex_ch

    doc.close()

    if not chapters_meta or len(chapters_meta) < 2:
        total = len(raw_pages)
        step = max(total // 5, 1)
        chapters_meta = [{"page": i, "title": f"بخش {idx+1}"}
                         for idx, i in enumerate(range(0, total, step))][:5]

    final_chapters = build_chapters_from_pages(raw_pages, chapters_meta)
    pages_clean = [clean_line(p) for p in raw_pages]

    return {
        "chapters": final_chapters[:30],
        "pages": pages_clean,
    }

def main():
    print("در حال دریافت کاتالوگ...")
    books = scrape_catalog()
    titles_cfg = load_titles_config()

    # حفظ کتاب‌های قبلی
    old_books = {}
    old_chapters = {}
    if os.path.exists("data/books.json"):
        try:
            with open("data/books.json", "r", encoding="utf-8") as f:
                old_books = json.load(f)
        except Exception:
            old_books = {}
    if os.path.exists("data/chapters.json.gz"):
        try:
            with gzip.open("data/chapters.json.gz", "rt", encoding="utf-8") as f:
                old_chapters = json.load(f)
        except Exception:
            old_chapters = {}

    books_index = dict(old_books)
    chapters_data = dict(old_chapters)

    for grade in GRADES:
        for subj_key in SUBJECTS.keys():
            key = f"{grade}:{subj_key}"
            chosen = pick_book(books, grade, subj_key)
            if not chosen:
                if key in books_index:
                    print(f"⚠️ {key} در کاتالوگ پیدا نشد؛ نسخه قبلی حفظ شد: {books_index[key]}")
                else:
                    print(f"❌ {key} نه پیدا شد و نه قبلاً ذخیره شده بود.")
                continue
            bid = chosen["id"]
            print(f"✅ {key} -> {chosen['title']} (id={bid})")
            books_index[key] = {"id": bid, "title": chosen["title"]}

            try:
                pdf_path = download_pdf(bid)
                titles_list = titles_cfg.get(key)
                data = extract_book_data(pdf_path, titles_list=titles_list)
                chapters_data[bid] = data
                titles_str = " | ".join([c["title"][:22] for c in data["chapters"][:5]])
                print(f"   📖 {len(data['chapters'])} فصل، {len(data['pages'])} صفحه | {titles_str}...")
            except Exception as e:
                print(f"   ❌ خطا در {bid}: {e}")
            time.sleep(1)

    with open("data/books.json", "w", encoding="utf-8") as f:
        json.dump(books_index, f, ensure_ascii=False, indent=2)

    with gzip.open("data/chapters.json.gz", "wt", encoding="utf-8") as f:
        json.dump(chapters_data, f, ensure_ascii=False)

    print("🎉 ذخیره شد: data/books.json و data/chapters.json.gz")

if __name__ == "__main__":
    main()
