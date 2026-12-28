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

GRADES = [4, 5, 6]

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

BAD_WORDS = ["راهنمای معلم", "کتاب کار", "کار و تمرین", "پاسخ", "تمرین", "آزمون", "نگارش"]

FA_NUM_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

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
    for page in range(0, 4):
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

    candidates = []
    for b in books:
        full = norm_fa(b["title"] + " " + b["text"])
        if not any(gk in full for gk in grade_kws):
            continue
        if not any(sk in full for sk in subj_kws):
            continue
        if subject_key == "farsi" and "نگارش" in full:
            continue
        if "کتاب کار" in full or "راهنمای معلم" in full or "کار و تمرین" in full:
            continue
        candidates.append(b)

    if not candidates:
        return None

    def score(b):
        full = norm_fa(b["title"] + " " + b["text"])
        s = 0
        if "کتاب دانش" in full or "دانش‌آموز" in full:
            s -= 100
        if any(bad in full for bad in BAD_WORDS):
            s += 50
        s += len(b["title"])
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

# ---------------- کش عنوان‌ها از titles.json ----------------

def load_titles_config():
    path = "data/titles.json"
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print("خطا در خواندن titles.json:", e)
    return {}

# ---------------- پیدا کردن صفحه شروع هر عنوان ----------------

def find_page_for_title(page_texts_norm, item, min_page_idx=0):
    """
    item می‌تواند رشته یا دیکشنری {title, search, page} باشد.
    صفحه (اندیس صفر-مبنا) را برمی‌گرداند یا None.
    """
    if isinstance(item, dict):
        if isinstance(item.get("page"), int) and item["page"] > 0:
            return item["page"] - 1
        display_title = item.get("title", "")
        search = item.get("search") or display_title
    else:
        display_title = str(item)
        search = display_title

    # حذف پیشوندهای فصل/درس برای جستجو
    clean_search = re.sub(r"^(فصل|درس|بخش|واحد)\s*[0-9۰-۹一二三四五六七八九十اولدومسومچهارمپنجمششمعنوان]+\s*[:.\-]?\s*", "", search).strip()
    candidates = []
    for s in (search, clean_search):
        if s and len(s) >= 3:
            candidates.append(s)
    # اگر چند کلمه است، عبارت کوتاه‌تر (۲ کلمه اول) هم اضافه کن
    for s in list(candidates):
        parts = s.split()
        if len(parts) > 2:
            candidates.append(" ".join(parts[:2]))

    compact_cands = [norm_compact(c) for c in candidates if len(norm_compact(c)) >= 3]

    for idx in range(min_page_idx, len(page_texts_norm)):
        ptxt = page_texts_norm[idx]
        # از صفحات فهرست رد شو
        head_hits = 0
        for ln in ptxt.splitlines()[:15]:
            if re.search(r"(?:فصل|درس|بخش|واحد)\s*[0-9۰-۹]", ln):
                head_hits += 1
        if head_hits >= 3 and len(ptxt) < 1500:
            continue

        head_area = norm_compact("\n".join(ptxt.splitlines()[:12]))
        for cc in compact_cands:
            if cc and cc in head_area:
                return idx
    return None

def find_chapters_by_titles(page_texts_norm, titles_list):
    results = []
    last_page = 0
    for item in titles_list:
        title = item.get("title") if isinstance(item, dict) else str(item)
        pg = find_page_for_title(page_texts_norm, item, min_page_idx=max(0, last_page - 2))
        if pg is None:
            pg = find_page_for_title(page_texts_norm, item, min_page_idx=0)
        if pg is not None:
            results.append({"page": pg, "title": title})
            last_page = pg
    return results

# ---------------- استخراج خودکار پشتیبان ----------------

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
    # حذف تکراری‌ها بر اساس صفحه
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
    for idx, ch in enumerate(chapters_meta):
        start = ch["page"]
        end = chapters_meta[idx + 1]["page"] if idx + 1 < len(chapters_meta) else len(pages_raw)
        if end <= start:
            end = min(start + 3, len(pages_raw))
        txt = "\n".join(pages_raw[start:end]).strip()
        if len(txt) > 150:
            final_chapters.append({"title": ch["title"], "text": txt})
    return final_chapters

def extract_book_data(pdf_path, titles_list=None):
    doc = fitz.open(pdf_path)
    raw_pages = [page.get_text("text") or "" for page in doc]

    chapters_meta = []
    if titles_list:
        norm_pages = [norm_fa(p) for p in raw_pages]
        chapters_meta = find_chapters_by_titles(norm_pages, titles_list)
        print(f"   🔎 با titles.json: {len(chapters_meta)} از {len(titles_list)} عنوان پیدا شد")

    if len(chapters_meta) < 2:
        outline_ch = extract_chapters_from_outline(doc)
        if len(outline_ch) >= 2:
            print(f"   📑 از بوک‌مارک PDF: {len(outline_ch)} بخش")
            chapters_meta = outline_ch

    if len(chapters_meta) < 2:
        norm_pages = [norm_fa(p) for p in raw_pages]
        regex_ch = extract_chapters_by_regex(norm_pages)
        if len(regex_ch) >= 2:
            print(f"   🔠 از الگوی متن: {len(regex_ch)} بخش")
            chapters_meta = regex_ch

    doc.close()

    if len(chapters_meta) < 2:
        # تقسیم مساوی
        total = len(raw_pages)
        step = max(total // 5, 1)
        chapters_meta = [{"page": i, "title": f"بخش {idx+1}"}
                         for idx, i in enumerate(range(0, total, step))][:5]

    # مرتب‌سازی بر اساس صفحه
    chapters_meta.sort(key=lambda x: x["page"])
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

    books_index = {}
    chapters_data = {}

    for grade in GRADES:
        for subj_key in SUBJECTS.keys():
            key = f"{grade}:{subj_key}"
            chosen = pick_book(books, grade, subj_key)
            if not chosen:
                print("❌ پیدا نشد:", key)
                continue
            bid = chosen["id"]
            print(f"✅ {key} -> {chosen['title']} (id={bid})")
            books_index[key] = {"id": bid, "title": chosen["title"]}

            if bid in chapters_data:
                continue

            try:
                pdf_path = download_pdf(bid)
                titles_list = titles_cfg.get(key)
                data = extract_book_data(pdf_path, titles_list=titles_list)
                chapters_data[bid] = data
                titles_str = ", ".join([c["title"][:25] for c in data["chapters"][:4]])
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
