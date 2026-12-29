import os, re, json, gzip, time, requests, fitz
from bs4 import BeautifulSoup
from urllib.parse import urljoin, quote

BASE = "http://www.chap.sch.ir"
PRIMARY_URL = BASE + quote("/category/دوره/دوره-آموزش-ابتدایی")
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"}
os.makedirs("data", exist_ok=True); os.makedirs("cache", exist_ok=True)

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
    "social": {"label": "تعلیمات اجتماعی", "keywords": ["مطالعات اجتماعی", "تعلیمات اجتماعی", "اجتماعی"]},
}
GRADE_SUBJECTS = {
    1: ["math", "farsi", "science"], 2: ["math", "farsi", "science"],
    3: ["math", "farsi", "science", "social"], 4: ["math", "farsi", "science", "social"],
    5: ["math", "farsi", "science", "social"], 6: ["math", "farsi", "science", "social"],
}
BAD_WORDS = ["راهنمای معلم", "کتاب کار", "کار و تمرین", "پاسخ", "تمرین", "آزمون", "نگارش"]
FA_NUM_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
ORDINAL_MAP = {"اول":"1","یک":"1","دوم":"2","دو":"2","سوم":"3","سه":"3","چهارم":"4","چهار":"4","پنجم":"5","پنج":"5","ششم":"6","شش":"6","هفتم":"7","هفت":"7","هشتم":"8","هشت":"8","نهم":"9","نه":"9","دهم":"10","ده":"10","یازدهم":"11","یازده":"11","دوازدهم":"12","دوازده":"12"}

def norm_fa(s):
    if not s: return ""
    return s.replace("ي","ی").replace("ك","ک").replace("\u200c"," ").translate(FA_NUM_MAP)

def norm_compact(s):
    return re.sub(r"[\s\-:،,.؛;()\[\]{}«»\"'!؟?]+", "", norm_fa(s))

def is_bad_code_title(t):
    if not t: return True
    tc = t.strip()
    if re.search(r"[A-Za-z]", tc) and len(re.findall(r"[A-Za-z]", tc)) >= 2: return True
    if re.match(r"^[\d\-\s\._]+$", tc): return True
    if re.search(r"\bC\d{2,}\b", tc): return True
    return False

def is_sentence_like(t):
    if not t: return True
    tc = t.strip()
    if len(tc) > 55: return True
    if re.search(r"[.؟?!]", tc): return True
    if any(w in tc for w in ["است.", "می‌شود", "هستند", "بوده"]): return True
    return False

def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30); r.raise_for_status(); return r

def scrape_catalog():
    books, seen = [], set()
    for page in range(0, 10):
        url = PRIMARY_URL if page == 0 else f"{PRIMARY_URL}?page={page}"
        try: r = fetch(url)
        except Exception as e: print("کاتالوگ:", e); break
        soup = BeautifulSoup(r.text, "html.parser"); found = 0
        for a in soup.find_all("a", href=True):
            m = re.search(r"/books/(\d+)", a["href"])
            if not m: continue
            bid = m.group(1)
            if bid in seen: continue
            title = a.get_text(" ", strip=True)
            if len(title) < 2: continue
            card = a.find_parent(["div","article","li","tr","td"]) or a.parent
            card_text = card.get_text(" ", strip=True) if card else title
            seen.add(bid); books.append({"id": bid, "title": title[:90], "text": norm_fa(title+" "+card_text)[:300]}); found += 1
        if found == 0: break
    print("تعداد کتاب:", len(books)); return books

def pick_book(books, grade, subject_key):
    gkws = [norm_fa(x) for x in GRADE_KEYWORDS.get(grade, [])]
    skws = [norm_fa(x) for x in SUBJECTS[subject_key]["keywords"]]
    def flt(strict=True):
        res = []
        for b in books:
            full = norm_fa(b["title"]+" "+b["text"])
            if not any(k in full for k in gkws): continue
            if not any(k in full for k in skws): continue
            if subject_key == "farsi" and "نگارش" in full: continue
            if strict and any(x in full for x in ("کتاب کار","راهنمای معلم","کار و تمرین")): continue
            res.append(b)
        return res
    cands = flt(True) or flt(False)
    if not cands: return None
    cands.sort(key=lambda b: len(b["title"]) + (50 if any(x in norm_fa(b["text"]) for x in BAD_WORDS) else 0) - (100 if "دانش‌آموز" in norm_fa(b["text"]) else 0))
    return cands[0]

def get_pdf_url(book_id):
    url = f"{BASE}/books/{book_id}"; r = fetch(url); soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.find_all("a", href=True):
        h = a["href"].lower()
        if ".pdf" in h or "lbooks" in h: return urljoin(url, a["href"])
    for tag in soup.select("iframe[src], object[data], embed[src]"):
        src = tag.get("src") or tag.get("data")
        if src and (".pdf" in src.lower() or "lbooks" in src.lower()): return urljoin(url, src)
    return None

def download_pdf(book_id):
    path = f"cache/{book_id}.pdf"
    if os.path.exists(path) and os.path.getsize(path) > 100000: return path
    pdf_url = get_pdf_url(book_id)
    if not pdf_url: raise Exception("لینک PDF نشد")
    r = requests.get(pdf_url, headers={**HEADERS,"Referer":f"{BASE}/books/{book_id}"}, timeout=180); r.raise_for_status()
    with open(path,"wb") as f: f.write(r.content)
    return path

def load_titles_config():
    path = "data/titles.json"
    if os.path.exists(path):
        try:
            with open(path,"r",encoding="utf-8") as f: return json.load(f)
        except Exception as e: print("titles:", e)
    return {}

def is_toc_page(ptxt):
    lines = [l.strip() for l in ptxt.splitlines() if l.strip()]
    if len(lines) < 5: return False
    hits = sum(1 for l in lines[:25] if re.search(r"^(?:فصل|درس|بخش|واحد|تم|نگاره)\s*[0-9۰-۹]", l))
    return hits >= 3 and len(ptxt) < 1800

def extract_chapter_number(title):
    t = norm_fa(title)
    m = re.search(r"(?:فصل|درس|بخش|واحد|تم|نگاره)\s*([0-9]+)", t)
    if m: return int(m.group(1))
    m = re.search(r"(?:فصل|درس|بخش|واحد|تم|نگاره)\s*(\S+)", t)
    if m and m.group(1).strip(":.- ") in ORDINAL_MAP: return int(ORDINAL_MAP[m.group(1).strip(":.- ")])
    return None

def title_search_terms(title):
    t = norm_fa(title)
    clean = re.sub(r"^(?:فصل|درس|بخش|واحد|تم|نگاره)\s*[0-9一二三四五六七八九十اولدومسومچهارمپنجمششمعنوان]+\s*[:.\-]?\s*", "", t).strip()
    terms = [s for s in (t, clean) if s and len(s) >= 2]
    if clean:
        parts = clean.split()
        if len(parts) >= 2: terms.append(" ".join(parts[:2]))
        if len(parts) >= 3: terms.append(" ".join(parts[-2:]))
    out, seen = [], set()
    for x in terms:
        c = norm_compact(x)
        if len(c) >= 2 and c not in seen: seen.add(c); out.append(c)
    return out

def find_page_by_number(pages_norm, num, min_idx):
    if num is None: return None
    num_str = str(num)
    pats = [re.compile(rf"^\s*(?:فصل|درس|بخش|واحد|تم|نگاره)\s*{num_str}\b", re.MULTILINE)]
    for w, d in ORDINAL_MAP.items():
        if d == num_str: pats.append(re.compile(rf"^\s*(?:فصل|درس|بخش|واحد|تم|نگاره)\s*{re.escape(w)}\b", re.MULTILINE))
    for idx in range(min_idx, len(pages_norm)):
        ptxt = pages_norm[idx]
        if is_toc_page(ptxt): continue
        head = "\n".join(ptxt.splitlines()[:25])
        if any(p.search(head) for p in pats): return idx
    return None

def find_page_for_title(pages_norm, item, min_idx=0):
    if isinstance(item, dict):
        if isinstance(item.get("page"), int) and item["page"] > 0: return item["page"] - 1
        title = item.get("title",""); search = item.get("search") or title
    else:
        title = str(item); search = title
    terms = title_search_terms(search)
    # ۱) خطوط اول صفحه
    for idx in range(min_idx, len(pages_norm)):
        ptxt = pages_norm[idx]
        if is_toc_page(ptxt): continue
        head_area = norm_compact("\n".join(ptxt.splitlines()[:25]))
        if any(term and term in head_area for term in terms): return idx
    # ۲) کل صفحه
    for idx in range(min_idx, len(pages_norm)):
        ptxt = pages_norm[idx]
        if is_toc_page(ptxt): continue
        if any(term and term in norm_compact(ptxt) for term in terms): return idx
    # ۳) شماره فصل/درس
    pg = find_page_by_number(pages_norm, extract_chapter_number(title), min_idx)
    if pg is not None: return pg
    # ۴) از ابتدا
    for idx in range(0, len(pages_norm)):
        ptxt = pages_norm[idx]
        if is_toc_page(ptxt): continue
        head_area = norm_compact("\n".join(ptxt.splitlines()[:25]))
        if any(term and term in head_area for term in terms): return idx
    return None

def find_chapters_by_titles(pages_norm, titles_list):
    results, last_page = [], 0
    for item in titles_list:
        title = item.get("title") if isinstance(item, dict) else str(item)
        pg = find_page_for_title(pages_norm, item, max(0, last_page))
        if pg is None: pg = find_page_for_title(pages_norm, item, max(0, last_page - 5))
        if pg is not None and pg >= last_page:
            results.append({"page": pg, "title": title, "found": True}); last_page = pg
        else:
            results.append({"page": None, "title": title, "found": False})
    n = len(results)
    for i, r in enumerate(results):
        if r["found"]: continue
        prev_p = next((results[j]["page"] for j in range(i-1,-1,-1) if results[j]["found"]), None)
        next_p = next((results[j]["page"] for j in range(i+1,n) if results[j]["found"]), None)
        if prev_p is not None and next_p is not None: r["page"] = (prev_p + next_p)//2
        elif prev_p is not None: r["page"] = prev_p + 1
        elif next_p is not None: r["page"] = max(0, next_p - 1)
        else: r["page"] = 0
        r["found"] = True
    out, last = [], 0
    for r in results:
        pg = max(r["page"], last); out.append({"page": pg, "title": r["title"]}); last = pg
    return out

# Regex سخت‌گیرانه: فقط ابتدای خط و بدون جمله
HEAD_RE = re.compile(
    r"^\s*(?:فصل|درس|بخش|واحد|تم|نگاره)\s*[:.\-]?\s*"
    r"(?:[0-9]{1,2}|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم|یازدهم|دوازدهم|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده)"
    r"(?:\s*[:.\-]?\s*[^\n\.\!\؟\?]{0,35})?$",
    re.MULTILINE,
)

def clean_line(ln): return re.sub(r"\s+"," ",ln).strip()

def extract_chapters_from_outline(doc):
    try: toc = doc.get_toc(simple=True)
    except Exception: toc = []
    chs = []
    for lvl, title, page in toc:
        if not title or not isinstance(page,int): continue
        t = clean_line(norm_fa(title))
        if len(t) < 3 or any(k in t for k in ("فهرست","مقدمه","پیشگفتار","ضمیمه")): continue
        if is_bad_code_title(t) or is_sentence_like(t): continue
        chs.append({"page": max(0,page-1), "title": t[:55]})
    seen, out = set(), []
    for c in chs:
        if c["page"] in seen: continue
        seen.add(c["page"]); out.append(c)
    return out

def extract_chapters_by_regex(pages_norm):
    found = []
    for i, ptxt in enumerate(pages_norm):
        lines = [clean_line(l) for l in ptxt.splitlines() if clean_line(l)]
        if not lines: continue
        for l in lines[:12]:
            if len(l) > 65: continue
            m = HEAD_RE.match(l)
            if m:
                title = clean_line(l)
                if not is_bad_code_title(title) and not is_sentence_like(title):
                    found.append((i, title[:55]))
                break
    chs, seen = [], set()
    for i, title in found:
        key = (title, i//2)
        if key in seen: continue
        seen.add(key); chs.append({"page": i, "title": title})
    return chs

def build_chapters_from_pages(pages_raw, meta):
    out, total = [], len(pages_raw)
    for idx, ch in enumerate(meta):
        start = ch["page"]; nxt = meta[idx+1]["page"] if idx+1 < len(meta) else total
        end = min(max(nxt, start+1), total)
        if start >= total: continue
        txt = "\n".join(pages_raw[start:end]).strip()
        if len(txt) > 80: out.append({"title": ch["title"], "text": txt})
    return out

def extract_book_data(pdf_path, titles_list=None):
    doc = fitz.open(pdf_path)
    raw = [p.get_text("text") or "" for p in doc]
    norm = [norm_fa(p) for p in raw]
    meta = []
    if titles_list:
        meta = find_chapters_by_titles(norm, titles_list)
        print(f"   titles.json: {len(meta)} عنوان")
        # اگر تعداد پیدا شده خیلی کم بود و کتاب titles داره، از outline/فقط برای پرکردن استفاده نکن تا ترتیب بهم نریزه
    if not meta or len(meta) < 2:
        outline_ch = extract_chapters_from_outline(doc)
        if len(outline_ch) >= 2: print(f"   outline: {len(outline_ch)}"); meta = outline_ch
    if not meta or len(meta) < 2:
        regex_ch = extract_chapters_by_regex(norm)
        if len(regex_ch) >= 2: print(f"   regex: {len(regex_ch)}"); meta = regex_ch
    doc.close()
    if not meta or len(meta) < 2:
        total = len(raw); step = max(total//5, 1)
        meta = [{"page": i, "title": f"بخش {idx+1}"} for idx,i in enumerate(range(0,total,step))][:5]
    return {"chapters": build_chapters_from_pages(raw, meta)[:30], "pages": [clean_line(p) for p in raw]}

def main():
    print("کاتالوگ...")
    books = scrape_catalog(); titles_cfg = load_titles_config()
    old_books, old_chapters = {}, {}
    if os.path.exists("data/books.json"):
        try:
            with open("data/books.json","r",encoding="utf-8") as f: old_books = json.load(f)
        except Exception: pass
    if os.path.exists("data/chapters.json.gz"):
        try:
            with gzip.open("data/chapters.json.gz","rt",encoding="utf-8") as f: old_chapters = json.load(f)
        except Exception: pass
    books_index, chapters_data = dict(old_books), dict(old_chapters)
    for grade in GRADES:
        for subj_key in GRADE_SUBJECTS.get(grade, list(SUBJECTS.keys())):
            key = f"{grade}:{subj_key}"
            chosen = pick_book(books, grade, subj_key)
            if not chosen:
                print(f"⚠️ {key} پیدا نشد؛ قبلی حفظ شد" if key in books_index else f"❌ {key}")
                continue
            bid = chosen["id"]; print(f"✅ {key} -> {chosen['title']} ({bid})")
            books_index[key] = {"id": bid, "title": chosen["title"]}
            try:
                pdf_path = download_pdf(bid)
                data = extract_book_data(pdf_path, titles_list=titles_cfg.get(key))
                chapters_data[bid] = data
                print("   📖", len(data["chapters"]), "فصل |", " | ".join(c["title"][:20] for c in data["chapters"][:5]))
            except Exception as e: print("   ❌", bid, e)
            time.sleep(1)
    with open("data/books.json","w",encoding="utf-8") as f: json.dump(books_index,f,ensure_ascii=False,indent=2)
    with gzip.open("data/chapters.json.gz","wt",encoding="utf-8") as f: json.dump(chapters_data,f,ensure_ascii=False)
    print("🎉 ذخیره شد.")

if __name__ == "__main__": main()
