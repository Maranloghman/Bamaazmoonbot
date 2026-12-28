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
            print("خطا در دریافت کاتالوگ:", e)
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
    print("تعداد کتاب‌های کاتالوگ:", len(books))
    return books

def pick_book(books, grade, subject_key):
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

def extract_chapters(pdf_path):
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

    return chapters[:25]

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
                chapters = extract_chapters(pdf_path)
                chapters_data[bid] = chapters
                print(f"   📖 {len(chapters)} فصل استخراج شد")
            except Exception as e:
                print(f"   ❌ خطا در استخراج {bid}: {e}")
            time.sleep(1)

    with open("data/books.json", "w", encoding="utf-8") as f:
        json.dump(books_index, f, ensure_ascii=False, indent=2)

    with gzip.open("data/chapters.json.gz", "wt", encoding="utf-8") as f:
        json.dump(chapters_data, f, ensure_ascii=False)

    print("🎉 ذخیره شد: data/books.json و data/chapters.json.gz")

if __name__ == "__main__":
    main()
