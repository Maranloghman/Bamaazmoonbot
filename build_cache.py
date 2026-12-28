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
        if any(bad in full for bad in BAD_WORDS):
            # برای فارسی، خود کتاب «فارسی» باید بماند؛ فقط اگر کلمه بد غالب بود رد کن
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

HEAD_RE = re.compile(
    r"(?:فصل|درس|بخش|واحد)\s*[:.\-]?\s*"
    r"(?:[0-9]{1,2}|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم|یازدهم|دوازدهم|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده|یازده|دوازده)"
    r"(?:\s*[:.\-]?\s*[^\n]{0,45})?"
)

def clean_line(ln: str) -> str:
    return re.sub(r"\s+", " ", ln).strip()

def extract_book_data(pdf_path):
    doc = fitz.open(pdf_path)
    raw_pages = [page.get_text("text") or "" for page in doc]
    doc.close()

    norm_pages = [norm_fa(p) for p in raw_pages]

    # پیدا کردن عناوین فصل/درس در بالای هر صفحه، با فیلتر کردن صفحات فهرست
    found = []  # [(page_idx, title)]
    for i, ptxt in enumerate(norm_pages):
        lines = [clean_line(l) for l in ptxt.splitlines() if clean_line(l)]
        if not lines:
            continue
        # اگر صفحه فهرست بود (چند عنوان پشت سر هم)، رد کن
        page_head_hits = 0
        for l in lines[:15]:
            if HEAD_RE.search(l):
                page_head_hits += 1
        if page_head_hits >= 3 and len(ptxt) < 1500:
            continue

        for l in lines[:12]:
            m = HEAD_RE.search(l)
            if m:
                title = clean_line(m.group(0))
                # عنوان خیلی کوتاه/بی‌معنی نباشد
                if len(title) >= 5:
                    found.append((i, title[:60]))
                break

    # حذف تکراری‌های پشت سر هم یا با فاصله کم
    chapters = []
    seen_titles = set()
    for i, title in found:
        key = (title, i // 2)
        if key in seen_titles:
            continue
        seen_titles.add(key)
        chapters.append({"page": i, "title": title})

    # اگر تعداد عناوین کم بود، صفحه‌ها را به بخش‌های منطقی تقسیم کن
    if len(chapters) < 3:
        chapters = []
        total = len(norm_pages)
        step = max(total // 5, 1)
        for i in range(0, total, step):
            chapters.append({"page": i, "title": f"بخش {len(chapters)+1}"})
            if len(chapters) >= 5:
                break

    # ساخت متن هر فصل بر اساس صفحه شروع تا صفحه شروع فصل بعدی
    final_chapters = []
    for idx, ch in enumerate(chapters):
        start = ch["page"]
        end = chapters[idx + 1]["page"] if idx + 1 < len(chapters) else len(raw_pages)
        if end <= start:
            end = min(start + 3, len(raw_pages))
        text_parts = []
        for p in range(start, end):
            text_parts.append(raw_pages[p])
        txt = "\n".join(text_parts).strip()
        if len(txt) > 150:
            final_chapters.append({"title": ch["title"], "text": txt})

    if not final_chapters:
        # آخرین راه‌حل: کل متن به ۵ بخش
        full = "\n".join(raw_pages)
        chunk = max(len(full) // 5, 4000)
        for i in range(5):
            part = full[i * chunk:(i + 1) * chunk].strip()
            if len(part) > 200:
                final_chapters.append({"title": f"بخش {i+1}", "text": part})

    # ذخیره متن هر صفحه به صورت جدا برای قابلیت «صفحه خاص»
    pages_clean = [clean_line(p) for p in raw_pages]

    return {
        "chapters": final_chapters[:25],
        "pages": pages_clean,
    }

def main():
    print("در حال دریافت کاتالوگ...")
    books = scrape_catalog()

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
                data = extract_book_data(pdf_path)
                chapters_data[bid] = data
                print(f"   📖 {len(data['chapters'])} فصل، {len(data['pages'])} صفحه")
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
