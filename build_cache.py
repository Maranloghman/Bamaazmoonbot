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
    1: ["math", "farsi"], 2: ["math", "farsi"],
    3: ["math", "farsi", "science", "social"], 4: ["math", "farsi", "science", "social"],
    5: ["math", "farsi", "science", "social"], 6: ["math", "farsi", "science", "social"],
}

# Restrict supplemental headings to the structural labels used by each subject.
SUBJECT_CHAPTER_PREFIXES = {
    "math": {"فصل"},
    "farsi": {"درس", "نگاره"},
    "science": {"درس", "فصل"},
    "social": {"درس", "فصل"},
}
BAD_WORDS = ["راهنمای معلم", "کتاب کار", "کار و تمرین", "پاسخ", "تمرین", "آزمون", "نگارش"]
FA_NUM_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
ORDINAL_MAP = {
    "اول":"1","یک":"1","دوم":"2","دو":"2","سوم":"3","سه":"3",
    "چهارم":"4","چهار":"4","پنجم":"5","پنج":"5","ششم":"6","شش":"6",
    "هفتم":"7","هفت":"7","هشتم":"8","هشت":"8","نهم":"9","نه":"9",
    "دهم":"10","ده":"10","یازدهم":"11","یازده":"11","دوازدهم":"12","دوازده":"12",
    "سیزدهم":"13","چهاردهم":"14","پانزدهم":"15","شانزدهم":"16",
    "هفدهم":"17","هجدهم":"18","نوزدهم":"19","بیستم":"20",
}
ORDINAL_REVERSE = {
    v: k for k, v in ORDINAL_MAP.items()
    if k in ("اول","دوم","سوم","چهارم","پنجم","ششم","هفتم","هشتم","نهم","دهم",
             "یازدهم","دوازدهم","سیزدهم","چهاردهم","پانزدهم","شانزدهم",
             "هفدهم","هجدهم","نوزدهم","بیستم")
}
ORDINAL_PATTERN = "|".join(
    re.escape(word) for word in sorted(ORDINAL_MAP, key=len, reverse=True)
)

# --- override عنوان‌های فارسی اول و اجتماعی سوم تا هیچ‌وقت بهم نریزند ---
OVERRIDE_TITLES = {
    "1:farsi": [
        {"title": "نگاره اول: سلام، خانه‌ی ما این‌جا است", "search": "نگاره اول"},
        {"title": "نگاره دوم: به مدرسه می‌رویم", "search": "نگاره دوم"},
        {"title": "نگاره سوم: کلاس من، کلاس تو", "search": "نگاره سوم"},
        {"title": "نگاره چهارم: بازی، شادی، تماشا", "search": "نگاره چهارم"},
        {"title": "درس اول: آب", "search": "درس اول"},
        {"title": "درس دوم: ابر", "search": "درس دوم"},
        {"title": "درس سوم: مدرسه", "search": "درس سوم"},
        {"title": "درس چهارم: توت", "search": "درس چهارم"},
        {"title": "درس پنجم: مادر", "search": "درس پنجم"},
        {"title": "درس ششم: روستا", "search": "درس ششم"},
        {"title": "درس هفتم: بوستان", "search": "درس هفتم"},
        {"title": "درس هشتم: نان", "search": "درس هشتم"},
        {"title": "درس نهم: ایران", "search": "درس نهم"},
        {"title": "درس دهم: بازار", "search": "درس دهم"},
        {"title": "درس یازدهم: تشدید", "search": "درس یازدهم"},
        {"title": "درس دوازدهم: صدای موج", "search": "درس دوازدهم"},
        {"title": "درس سیزدهم: علی و معصومه", "search": "درس سیزدهم"},
        {"title": "درس چهاردهم: رضا", "search": "درس چهاردهم"},
        {"title": "درس پانزدهم: پیامبر مهربان", "search": "درس پانزدهم"},
    ],
    "3:social": [
        {"title": "درس اول: من به دنیا آمدم", "search": "درس اول"},
        {"title": "درس دوم: من بزرگ‌تر شده‌ام", "search": "درس دوم"},
        {"title": "درس سوم: آیا ما مثل هم هستیم؟", "search": "درس سوم"},
        {"title": "درس چهارم: اعضای خانواده", "search": "درس چهارم"},
        {"title": "درس پنجم: چرا با هم همکاری می‌کنیم؟", "search": "درس پنجم"},
        {"title": "درس ششم: مقررات خانه‌ی ما", "search": "درس ششم"},
        {"title": "درس هفتم: از بزرگ‌ترها قدردانی کنیم", "search": "درس هفتم"},
        {"title": "درس هشتم: نیازهای خانواده چگونه تأمین می‌شود؟", "search": "درس هشتم"},
        {"title": "درس نهم: درست مصرف کنیم", "search": "درس نهم"},
        {"title": "درس دهم: بازیافت", "search": "درس دهم"},
        {"title": "درس یازدهم: خانه‌ام را دوست دارم", "search": "درس یازدهم"},
        {"title": "درس دوازدهم: خانه‌ها با هم تفاوت دارند", "search": "درس دوازدهم"},
        {"title": "درس سیزدهم: خانه‌ی شما چه شکلی است؟", "search": "درس سیزدهم"},
        {"title": "درس چهاردهم: از خانه محافظت کنیم", "search": "درس چهاردهم"},
        {"title": "درس پانزدهم: مدرسه‌ی دوست‌داشتنی ما", "search": "درس پانزدهم"},
        {"title": "درس شانزدهم: مکان‌های مدرسه را بشناسیم", "search": "درس شانزدهم"},
        {"title": "درس هفدهم: خانه‌ی شما کجاست؟", "search": "درس هفدهم"},
        {"title": "درس هجدهم: جهت‌های اصلی", "search": "درس هجدهم"},
        {"title": "درس نوزدهم: ایمنی در کوچه و خیابان", "search": "درس نوزدهم"},
    ],
}

def norm_fa(s):
    if not s: return ""
    s = s.replace("ي","ی").replace("ك","ک").replace("ۀ","ه").replace("ة","ه").replace("\u200c"," ")
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    return s.translate(FA_NUM_MAP)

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
    if any(w in tc for w in ["است.", "است ", "می‌شود", "می شود", "هستند", "بوده", "دارند", "کنند"]): return True
    if re.match(r"^(آن|این|وقتی|اگر|چون|زیرا|همان|همین)\b", tc): return True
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
        except Exception as e: print("خطای JSON در titles.json:", e)
    return {}

def is_toc_page(ptxt):
    lines = [l.strip() for l in ptxt.splitlines() if l.strip()]
    if len(lines) < 5: return False
    hits = sum(
        1 for line in lines[:25]
        if re.search(
            rf"^(?:فصل|درس|بخش|واحد|تم|نگاره)\s*(?:[0-9۰-۹]?|{ORDINAL_PATTERN})",
            norm_fa(line),
        )
    )
    return hits >= 3 and len(ptxt) < 1800

def extract_chapter_info(title):
    t = norm_fa(title)
    m = re.search(
        rf"(فصل|درس|بخش|واحد|تم|نگاره)\s*([0-9]+|{ORDINAL_PATTERN})",
        t,
    )
    if m:
        return m.group(1), m.group(2)
    return None, None

def title_search_terms(title):
    """Return deterministic, title-specific search terms before generic lesson numbers."""
    t = norm_fa(title)
    clean = re.sub(
        rf"^(?:فصل|درس|بخش|واحد|تم|نگاره)\s*(?:[0-9۰-۹]+|{ORDINAL_PATTERN})\s*[:.\-]?\s*",
        "",
        t,
    ).strip()
    out = []

    def add(value):
        term = norm_compact(value)
        if len(term) >= 2 and term not in out:
            out.append(term)

    if clean:
        add(clean)
        parts = clean.split()
        if len(parts) >= 2:
            add(" ".join(parts[:2]))
            add(" ".join(parts[-2:]))
    prefix, num = extract_chapter_info(title)
    if prefix and num:
        if num.isdigit():
            word = ORDINAL_REVERSE.get(num)
            if word:
                add(f"{prefix} {word}")
        else:
            digit = ORDINAL_MAP.get(num)
            if digit:
                add(f"{prefix} {digit}")
    add(t)
    return out

def find_page_by_number(pages_norm, prefix, num, min_idx):
    """Find a structural heading even when PDF extraction joins it to footer text."""
    if not prefix or not num:
        return None
    wanted = str(num)
    if not wanted.isdigit():
        wanted = ORDINAL_MAP.get(wanted, wanted)
    for idx in range(max(0, min_idx), len(pages_norm)):
        ptxt = pages_norm[idx]
        if is_toc_page(ptxt):
            continue
        for found_prefix, found_num, _ in extract_structural_headings(ptxt):
            normalized_num = found_num if found_num.isdigit() else ORDINAL_MAP.get(found_num, found_num)
            if found_prefix == prefix and normalized_num == wanted:
                return idx
    return None

def find_page_for_title(pages_norm, item, min_idx=0):
    if isinstance(item, dict):
        if isinstance(item.get("page"), int) and item["page"] > 0:
            return item["page"] - 1
        title = item.get("title", "")
        search = item.get("search") or title
    else:
        title = str(item)
        search = title

    # Search the actual lesson name first. A generic term such as "درس ۹"
    # must not win over the distinctive title "بوی نرگس".
    specific_terms = title_search_terms(title)
    fallback_terms = [term for term in title_search_terms(search) if term not in specific_terms]

    def find_terms(terms, start, in_heading=True):
        for term in terms:
            for idx in range(start, len(pages_norm)):
                ptxt = pages_norm[idx]
                if is_toc_page(ptxt):
                    continue
                area = "\n".join(ptxt.splitlines()[:25]) if in_heading else ptxt
                if term and term in norm_compact(area):
                    return idx
        return None

    prefix, num = extract_chapter_info(title)

    for terms in (specific_terms, fallback_terms):
        if not terms:
            continue
        page = find_terms(terms, max(0, min_idx), True)
        if page is None:
            page = find_terms(terms, max(0, min_idx), False)
        if page is not None:
            # Some textbooks place consecutive lesson titles on a nearly empty
            # divider page. If the distinctive title is found there, prefer a
            # later full-content page carrying the same lesson number.
            if len(clean_line(pages_norm[page])) < 120:
                later_numbered_page = find_page_by_number(
                    pages_norm, prefix, num, page + 1
                )
                if later_numbered_page is not None:
                    return later_numbered_page
            return page

    page = find_page_by_number(pages_norm, prefix, num, max(0, min_idx))
    if page is not None:
        return page

    return None

def find_chapters_by_titles(pages_norm, titles_list):
    """Keep only chapter boundaries found in the PDF; never invent page positions."""
    out = []
    last_page = -1
    for item in titles_list:
        title = item.get("title") if isinstance(item, dict) else str(item)
        page = find_page_for_title(pages_norm, item, max(0, last_page))
        if page is None and last_page >= 0:
            page = find_page_for_title(pages_norm, item, max(0, last_page - 5))
        if page is None or page <= last_page:
            continue
        out.append({"page": page, "title": title})
        last_page = page
    return out

HEAD_RE = re.compile(
    r"^\s*(?:فصل|درس|بخش|واحد|تم|نگاره)\s*[:.\-]?\s*"
    r"(?:[0-9]{1,2}|اول|دوم|سوم|چهارم|پنجم|ششم|هفتم|هشتم|نهم|دهم|یازدهم|دوازدهم)"
    r"(?:\s*[:.\-]?\s*[^\n\.\!\؟\?]{0,35})?$",
    re.MULTILINE,
)

def clean_line(ln): return re.sub(r"\s+"," ",ln).strip()

STRUCTURAL_HEADING_RE = re.compile(
    r"(?<![آ-یA-Za-z0-9])(?P<prefix>فصل|درس|بخش|واحد|تم|نگاره)\s*[:.\-]?\s*"
    + rf"(?P<num>[0-9۰-۹]{{1,2}}|{ORDINAL_PATTERN})"
    + r"(?:\s*[:.\-]?\s*(?P<title>[^\n]{0,55}?))?"
    + r"(?=\s+(?:فصل|درس|بخش|واحد|تم|نگاره)\s*[:.\-]?\s*"
    + rf"(?:[0-9۰-۹]{{1,2}}|{ORDINAL_PATTERN})|$)"
)

def extract_structural_headings(page_text):
    """Read headings in page header/footer zones, including headings merged with adjacent text."""
    lines = [clean_line(line) for line in (page_text or "").splitlines() if clean_line(line)]
    if not lines:
        return []
    # Chapter openers are not always in the first/last lines: some PDFs place
    # the heading in the middle of a designed page. Scan short heading-like
    # lines throughout the page, while rejecting long prose lines and matches
    # buried deep inside a line.
    found = []
    seen = set()
    for line in lines:
        if len(line) > 100:
            continue
        line_has_heading = False
        for match in STRUCTURAL_HEADING_RE.finditer(line):
            # The first heading must be near the line start. Once a genuine
            # heading has been found, allow further headings on that same
            # merged PDF line (for example, two consecutive lesson openers).
            if match.start() > 12 and not line_has_heading:
                continue
            prefix = match.group("prefix")
            number = match.group("num")
            title = clean_line(match.group("title") or "")
            identity = (prefix, number)
            if identity in seen:
                continue
            seen.add(identity)
            found.append((prefix, number, title))
            line_has_heading = True
    return found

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
    for i, page_text in enumerate(pages_norm):
        for prefix, number, heading_title in extract_structural_headings(page_text):
            title = f"{prefix} {number}"
            if heading_title:
                title += f": {heading_title}"
            title = clean_line(title)[:70]
            if not is_bad_code_title(title) and not is_sentence_like(title):
                found.append((i, title))
    chapters, seen = [], set()
    for page, title in found:
        prefix, number = extract_chapter_info(title)
        normalized_number = number if number and number.isdigit() else ORDINAL_MAP.get(number, number)
        identity = (page, prefix, normalized_number)
        if identity in seen:
            continue
        seen.add(identity)
        chapters.append({"page": page, "title": title})
    return chapters

def filter_chapter_candidates_by_prefix(candidates, allowed_prefixes):
    """Drop supplemental headings whose structural prefix is invalid for a subject."""
    if not allowed_prefixes:
        return list(candidates or [])
    filtered = []
    for candidate in candidates or []:
        prefix, _ = extract_chapter_info(candidate.get("title", ""))
        if prefix in allowed_prefixes:
            filtered.append(candidate)
    return filtered


def merge_chapter_candidates(primary, supplemental):
    """Merge explicit titles with PDF outline/heading discoveries without duplicate lessons."""
    merged = []
    seen_pages = set()
    identities = set()

    def identity(title):
        prefix, num = extract_chapter_info(title)
        if prefix and num:
            canonical_num = num if num.isdigit() else ORDINAL_MAP.get(num, num)
            return (norm_compact(prefix), norm_compact(canonical_num))
        return ("title", norm_compact(title))

    for candidate in sorted(primary or [], key=lambda item: item["page"]):
        page = candidate.get("page")
        title = clean_line(str(candidate.get("title", "")))
        if not isinstance(page, int) or page < 0 or not title or page in seen_pages:
            continue
        merged.append({"page": page, "title": title})
        seen_pages.add(page)
        identities.add(identity(title))

    for candidate in sorted(supplemental or [], key=lambda item: item["page"]):
        page = candidate.get("page")
        title = clean_line(str(candidate.get("title", "")))
        if not isinstance(page, int) or page < 0 or not title or page in seen_pages:
            continue
        key = identity(title)
        if key in identities:
            continue
        merged.append({"page": page, "title": title})
        seen_pages.add(page)
        identities.add(key)

    return sorted(merged, key=lambda item: item["page"])


def build_chapters_from_pages(pages_raw, meta):
    out, total = [], len(pages_raw)
    for idx, ch in enumerate(meta):
        start = ch["page"]; nxt = meta[idx+1]["page"] if idx+1 < len(meta) else total
        end = min(max(nxt, start+1), total)
        if start >= total: continue
        txt = "\n".join(pages_raw[start:end]).strip()
        if len(txt) > 80: out.append({"title": ch["title"], "text": txt})
    return out

def extract_book_data(pdf_path, titles_list=None, allowed_prefixes=None):
    doc = fitz.open(pdf_path)
    raw = [p.get_text("text") or "" for p in doc]
    norm = [norm_fa(p) for p in raw]
    meta = []
    if titles_list:
        meta = find_chapters_by_titles(norm, titles_list)
        print(f"   titles.json/override: {len(meta)} عنوان")
        matched_titles = {norm_compact(item.get("title", "") if isinstance(item, dict) else str(item)) for item in meta}
        missing_titles = [
            item.get("title", "") if isinstance(item, dict) else str(item)
            for item in titles_list
            if norm_compact(item.get("title", "") if isinstance(item, dict) else str(item)) not in matched_titles
        ]
        if missing_titles:
            print("   ⚠️ عنوان‌های دستیِ پیدا‌نشده:", " | ".join(missing_titles[:20]))
            # Diagnostic output for unresolved headings.
            for item in titles_list:
                item_title = item.get("title", "") if isinstance(item, dict) else str(item)
                if norm_compact(item_title) in matched_titles:
                    continue
                prefix, number = extract_chapter_info(item_title)
                hits = []
                if prefix and number:
                    wanted = number if number.isdigit() else ORDINAL_MAP.get(number, number)
                    for page_index, page_text in enumerate(norm):
                        for found_prefix, found_number, found_title in extract_structural_headings(page_text):
                            found_number = found_number if found_number.isdigit() else ORDINAL_MAP.get(found_number, found_number)
                            if found_prefix == prefix and found_number == wanted:
                                hits.append(f"p{page_index + 1}:{clean_line(found_title)[:35]}")
                print("   [HEADING-DIAG]", item_title[:35], "=>", ", ".join(hits[:4]) if hits else "no structural heading detected")
                # Check whether the lesson's distinctive wording exists anywhere
                # in the PDF, even when no structural opener was detected.
                title_hits = []
                for term in title_search_terms(item_title):
                    for page_index, page_text in enumerate(norm):
                        if term and term in norm_compact(page_text):
                            title_hits.append(
                                f"p{page_index + 1}:{clean_line(page_text)[:100]}"
                            )
                            break
                    if len(title_hits) >= 3:
                        break
                print("   [TITLE-DIAG]", item_title[:35], "=>",
                      " | ".join(title_hits) if title_hits else "no title phrase found")
            print("   [BOUNDARY-DIAG]", ", ".join(
                f"p{item['page'] + 1}:{item['title'][:30]}" for item in meta
            ))
        # Focused diagnostic: verify that the Grade 3 Persian lesson title exists
        # in the downloaded textbook and whether the title matcher found it.
        if any("بوی نرگس" in norm_fa(str(item.get("title", "") if isinstance(item, dict) else item)) for item in titles_list):
            hits = [i for i, page_text in enumerate(norm) if norm_compact("بوی نرگس") in norm_compact(page_text)]
            print("   [VERIFY 3:farsi] exact-title page hits:", hits)
            print("   [VERIFY 3:farsi] matched boundaries:", json.dumps(meta, ensure_ascii=False))
            for page_index in hits[:3]:
                print(f"   [VERIFY 3:farsi] page {page_index + 1} raw_length: {len(raw[page_index])}")
                print(f"   [VERIFY 3:farsi] page {page_index + 1} raw_repr: {raw[page_index]!r}")
                for neighbor in range(max(0, page_index - 1), min(len(raw), page_index + 15)):
                    print(f"   [VERIFY 3:farsi] nearby page {neighbor + 1} length={len(raw[neighbor])} text={clean_line(raw[neighbor])[:1800]}")
            print("   [VERIFY 3:farsi] built chapters:", json.dumps(
                [{"title": c["title"], "length": len(c["text"]), "start": clean_line(c["text"])[:180]}
                 for c in build_chapters_from_pages(raw, meta)], ensure_ascii=False
            ))
    # Explicit title mappings are authoritative, but they may be incomplete.
    # Always supplement them with the PDF's own outline and detectable page headings.
    outline_ch = extract_chapters_from_outline(doc)
    regex_ch = extract_chapters_by_regex(norm)
    if allowed_prefixes:
        outline_before, regex_before = len(outline_ch), len(regex_ch)
        outline_ch = filter_chapter_candidates_by_prefix(outline_ch, allowed_prefixes)
        regex_ch = filter_chapter_candidates_by_prefix(regex_ch, allowed_prefixes)
        print(f"   subject filter: outline {outline_before}->{len(outline_ch)}, regex {regex_before}->{len(regex_ch)}")
    before = len(meta)
    meta = merge_chapter_candidates(meta, outline_ch)
    after_outline = len(meta)
    meta = merge_chapter_candidates(meta, regex_ch)
    if outline_ch:
        print(f"   outline: {len(outline_ch)} (added {after_outline - before})")
    if regex_ch:
        print(f"   regex: {len(regex_ch)} (added {len(meta) - after_outline})")
    doc.close()
    if not meta or len(meta) < 2:
        print("⚠️ مرزبندی فصل‌ها قابل اطمینان نیست؛ از ساخت فصل‌های حدسی خودداری شد.")
        return {"chapters": [], "pages": [clean_line(p) for p in raw]}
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
            titles_list = OVERRIDE_TITLES.get(key) or titles_cfg.get(key)
            try:
                pdf_path = download_pdf(bid)
                data = extract_book_data(pdf_path, titles_list=titles_list, allowed_prefixes=SUBJECT_CHAPTER_PREFIXES.get(subj_key))
                chapters_data[bid] = data
                print("   📖", len(data["chapters"]), "فصل |", " | ".join(c["title"][:20] for c in data["chapters"][:5]))
            except Exception as e: print("   ❌", bid, e)
            time.sleep(1)
    with open("data/books.json","w",encoding="utf-8") as f: json.dump(books_index,f,ensure_ascii=False,indent=2)
    with gzip.open("data/chapters.json.gz","wt",encoding="utf-8") as f: json.dump(chapters_data,f,ensure_ascii=False)
    print("🎉 ذخیره شد.")

if __name__ == "__main__": main()
