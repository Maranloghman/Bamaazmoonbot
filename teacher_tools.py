# -*- coding: utf-8 -*-
"""Teacher-facing lesson plan and learning-content generation."""
import html
import re
import unicodedata


def _clean(value, limit=1200):
    return str(value or "").strip()[:limit]


def _clean_list(value, limit=500, maximum=8):
    """Normalize a model-generated list without accepting strings as iterables."""
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if not isinstance(item, (str, int, float)):
            continue
        cleaned = _clean(item, limit)
        if cleaned:
            result.append(cleaned)
        if len(result) >= maximum:
            break
    return result


def _grade_guidance(grade):
    label = _clean(grade, 80)
    normalized = label.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    match = re.search(r"([1-6])", normalized)
    number = int(match.group(1)) if match else 0
    if not number:
        grade_words = {
            "اول": 1, "دوم": 2, "سوم": 3,
            "چهارم": 4, "پنجم": 5, "ششم": 6,
        }
        number = next((value for word, value in grade_words.items() if word in label), 0)
    if number in (1, 2):
        return (
            "دانش‌آموزان پایه اول و دوم: جمله‌های کوتاه، واژگان ساده، "
            "مثال‌های عینی و فعالیت‌های کوتاه با مشاهده، بازی و دست‌ورزی؛ "
            "از توضیح انتزاعی و تکلیف طولانی پرهیز کن."
        )
    if number in (3, 4):
        return (
            "دانش‌آموزان پایه سوم و چهارم: توضیح مرحله‌ای، مثال‌های روزمره، "
            "گفت‌وگوی هدایت‌شده، تمرین کاربردی و فعالیت دونفره یا گروهی کوتاه."
        )
    if number in (5, 6):
        return (
            "دانش‌آموزان پایه پنجم و ششم: مسئله‌های چندمرحله‌ای متناسب با کتاب، "
            "استدلال ساده، کاربرد آموخته‌ها، پژوهش کوتاه و فعالیت مشارکتی؛ "
            "از مطالب دوره متوسطه استفاده نکن."
        )
    return "سطح زبانی و شناختی را با پایه اعلام‌شده هماهنگ نگه دار و از مطالب دوره متوسطه پرهیز کن."


def _duration_minutes(value):
    digits = str(value or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    match = re.search(r"\d{1,3}", digits)
    return int(match.group()) if match else 0



_PERSIAN_STOPWORDS = {
    "و", "در", "به", "از", "با", "برای", "که", "را", "این", "آن", "یک",
    "های", "ها", "می", "شود", "است", "هست", "شد", "کرد", "کنند", "دارد",
    "باید", "تا", "یا", "اگر", "اما", "هم", "بر", "روی", "پس", "هر", "تو", "چه", "کی", "ما", "ای", "دو", "سه",
    "دانش", "آموز", "دانش‌آموز", "معلم", "کلاس", "درس", "متن", "فعالیت",
    "بخش", "مرحله", "مورد", "خود", "آنها", "ایشان", "باشد", "بود",
}


def _normalized_match_text(value):
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    text = re.sub(r"[ًٌٍَُِّْـ]", "", text)
    return re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).strip()


_PEDAGOGICAL_TOKENS = {
    "معلم", "دانش", "آموز", "آموزان", "کلاس", "گروه", "گروهی", "فردی", "متن", "درس",
    "بند", "جمله", "واژه", "کلمه", "عبارت", "مفهوم", "پیام", "اصلی", "هدف",
    "یادگیری", "آموزشی", "فعالیت", "مرحله", "مراحل", "تمرین", "پرسش", "سوال",
    "پاسخ", "ارزشیابی", "توضیح", "توصیف", "مقایسه", "دسته", "بندی", "بررسی",
    "استخراج", "پیدا", "مشخص", "بیان", "بازگو", "انتخاب", "مرتب", "نام", "نامگذاری",
    "خواندن", "خوانش", "نوشتن", "نوشتاری", "خواند", "میخواند", "نویسد", "بنویسد",
    "گفتگو", "گفت", "گو", "بحث", "ارائه", "نمایش", "نقاشی", "بازی", "جدول",
    "ستون", "کارت", "تصویر", "کاغذ", "مداد", "دفتر", "کتاب", "تخته", "ماژیک",
    "وسایل", "ابزار", "تکلیف", "خانه", "کوتاه", "روشن", "دقیق", "درست", "نادرست",
    "دلیل", "چرا", "چگونه", "چطور", "کدام", "نتیجه", "نکته", "تجربه", "نظر",
    "فکر", "پیشنهاد", "مرتبط", "مربوط", "متناسب", "مشارکت", "عملکرد", "پاسخگو",
    "کن", "کند", "کنند", "دهد", "شده", "خواهد", "بخواهد", "میخواهد", "میکند", "میدهند", "میدهد", "دهند", "دارد", "برد", "میبرد", "ثبت", "ببر", "هستند", "اشاره", "کسی", "بده", "درباره",
    "میگوید", "میگو", "وگو", "توصیفشده", "پایانی", "پایان", "آغاز", "شروع", "بوها", "دیدنی", "دیدن", "شنیدن", "شنود", "بیند", "ببیند", "حس", "بوییدن", "عناصر", "مشاهده", "شناسایی", "پایان",
}


def _meaningful_tokens(value):
    result = set()
    suffixes = ("ترین", "های", "ها", "تر", "ات", "یی", "ی", "مان", "تان")
    for token in _normalized_match_text(value).split():
        if len(token) < 2:
            continue
        for suffix in suffixes:
            if len(token) > len(suffix) + 2 and token.endswith(suffix):
                token = token[:-len(suffix)]
                break
        if len(token) >= 2 and token not in _PERSIAN_STOPWORDS:
            result.add(token)
    return result


def _validate_source_quote(quote, source, field_name):
    normalized_quote = _normalized_match_text(quote)
    normalized_source = _normalized_match_text(source)
    if len(normalized_quote) < 12 or normalized_quote not in normalized_source:
        raise ValueError(
            f"تطبیق منبع نامعتبر است: عبارت مستندِ «{field_name}» عیناً در متن منبع پیدا نشد."
        )
    if len(_meaningful_tokens(quote)) < 2:
        raise ValueError(f"عبارت مستندِ «{field_name}» برای اثبات ارتباط با متن کافی نیست.")


def _validate_source_alignment(data, source):
    alignment = data.get("source_alignment")
    if not isinstance(alignment, dict):
        raise ValueError("تحلیل محتوای متن منبع ارائه نشده است؛ طرح درس قابل تأیید نیست.")
    core_message = _clean(alignment.get("core_message"), 700)
    core_evidence = _clean(alignment.get("core_evidence"), 300)
    if len(core_message) < 25:
        raise ValueError("پیام اصلی درس به‌درستی استخراج نشده است.")
    _validate_source_quote(core_evidence, source, "پیام اصلی درس")
    if not _meaningful_tokens(core_message).intersection(_meaningful_tokens(core_evidence)):
        raise ValueError("پیام اصلی درس با شاهد نقل‌شده از متن ارتباط روشنی ندارد.")

    raw_concepts = alignment.get("concepts")
    if not isinstance(raw_concepts, list) or not 3 <= len(raw_concepts) <= 6:
        raise ValueError("باید دست‌کم سه مفهوم اصلی و متمایز از متن استخراج شود.")
    concepts = {}
    evidence_tokens = set()
    for concept in raw_concepts:
        if not isinstance(concept, dict):
            raise ValueError("ساختار مفاهیم اصلی درس معتبر نیست.")
        label = _clean(concept.get("label"), 100)
        evidence = _clean(concept.get("evidence"), 300)
        key = _normalized_match_text(label)
        if not key or key in concepts:
            raise ValueError("مفاهیم اصلی درس باید روشن و غیرتکراری باشند.")
        _validate_source_quote(evidence, source, f"مفهوم {label}")
        label_tokens = _meaningful_tokens(label)
        quote_tokens = _meaningful_tokens(evidence)
        if not label_tokens.intersection(quote_tokens):
            raise ValueError(f"مفهوم «{label}» با شاهد نقل‌شده از متن ارتباط واژگانی ندارد.")
        concepts[key] = {"label": label, "evidence": evidence, "tokens": quote_tokens}
        evidence_tokens.update(quote_tokens)
    if len(evidence_tokens) < 6:
        raise ValueError("مفاهیم استخراج‌شده تنوع کافی ندارند و احتمالاً فقط عنوان درس را بازگو می‌کنند.")
    concept_token_sets = [item["tokens"] for item in concepts.values()]
    for index, tokens in enumerate(concept_token_sets):
        other_tokens = set().union(*(concept_token_sets[:index] + concept_token_sets[index + 1:]))
        if not tokens - other_tokens:
            raise ValueError("مفاهیم اصلی درس از یکدیگر به اندازه کافی متمایز نیستند.")
    return {
        "core_message": core_message,
        "core_evidence": core_evidence,
        "concepts": concepts,
    }


def _grounded_items(items, field_name, source, concepts, minimum, maximum):
    if not isinstance(items, list) or not minimum <= len(items) <= maximum:
        raise ValueError(f"طرح درس ناقص است؛ تعداد موارد بخش «{field_name}» معتبر نیست.")
    result = []
    used_concepts = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"هر مورد در بخش «{field_name}» باید شاهد متنی داشته باشد.")
        text = _clean(item.get("text"), 700)
        evidence = _clean(item.get("evidence"), 300)
        concept_label = _clean(item.get("concept"), 100)
        concept_key = _normalized_match_text(concept_label)
        concept = concepts.get(concept_key)
        if not text or not concept:
            raise ValueError(f"ارتباط یکی از موارد بخش «{field_name}» با مفاهیم درس مشخص نیست.")
        _validate_source_quote(evidence, source, field_name)
        evidence_tokens = _meaningful_tokens(evidence)
        item_tokens = _meaningful_tokens(text)
        concept_tokens = _meaningful_tokens(concept_label)
        if (len(evidence_tokens.intersection(concept["tokens"])) < 1
                or not item_tokens.intersection(evidence_tokens | concept_tokens)):
            raise ValueError(f"یکی از موارد بخش «{field_name}» با شاهد متنی و مفهوم انتخاب‌شده هم‌خوان نیست.")
        unsupported = item_tokens - _meaningful_tokens(source) - concept_tokens - _PEDAGOGICAL_TOKENS
        if unsupported:
            terms = "، ".join(sorted(unsupported)[:4])
            raise ValueError(f"در بخش «{field_name}» واژه یا موضوع خارج از متن منبع دیده شد: {terms}")
        result.append(text)
        used_concepts.add(concept_key)
    return result, used_concepts

def generate_teacher_material(mode, grade, subject, chapter, source_text, call_ai, parse_json_safe):
    if mode not in ("lesson", "content"):
        raise ValueError("نوع محتوای آموزشی پشتیبانی نمی‌شود.")
    source = _clean(source_text, 6500)
    if len(source) < 120 or len(_meaningful_tokens(source)) < 12:
        raise ValueError("متن منبع برای استخراج محتوای واقعی درس کافی نیست؛ عنوان درس به‌تنهایی مبنای طرح درس نیست.")
    chapter_label = _clean(chapter, 160)
    if not re.match(r"^صفحه\s*\d+", chapter_label):
        title_tokens = _meaningful_tokens(chapter_label)
        if title_tokens and not title_tokens.intersection(_meaningful_tokens(source)):
            raise ValueError("متن منبع با عنوان مبحث انتخاب‌شده هم‌خوان نیست؛ از تولید طرح درس برای فصل اشتباه جلوگیری شد.")
    grade_guidance = _grade_guidance(grade)
    if mode == "lesson":
        task = """ابتدا متن منبع را کامل تحلیل کن؛ سپس فقط بر اساس همان متن طرح درس بساز. عنوان درس فقط شناسه است و هرگز برای حدس‌زدن موضوع، پیام یا فعالیت‌ها کافی نیست.
خروجی باید دقیقاً این کلیدها را داشته باشد:
"source_alignment": شیء شامل "core_message" پیام اصلی متن با زبان روشن، "core_evidence" یک عبارت عیناً کپی‌شده از متن که پیام را پشتیبانی کند، و "concepts" آرایه ۳ تا ۶ مفهوم واقعاً متمایز؛ هر مفهوم شیء با "label" و "evidence" که evidence عبارت عیناً کپی‌شده از متن باشد.
"objectives": آرایه ۳ تا ۵ شیء؛ هر شیء دارای "text" هدف قابل سنجش، "concept" دقیقاً یکی از labelهای source_alignment.concepts و "evidence" عبارت عیناً کپی‌شده از متن.
"prerequisites": آرایه پیش‌نیازهای واقعی و ضروری؛ اگر پیش‌نیاز خاصی لازم نیست، فقط خواندن متن و واژگان پایه را ذکر کن.
"engage": شیء دارای "text"، "concept" و "evidence"؛ شروع جذاب باید مستقیماً به یکی از مفاهیم متن وصل باشد.
"steps": آرایه ۳ تا ۶ شیء با "text"، "concept" و "evidence"؛ گام‌ها به ترتیب تدریس باشند و از خواندن/مشاهده متن به فهم، تحلیل و بیان یادگیری برسند.
"activities": آرایه ۲ تا ۴ شیء با "text"، "concept" و "evidence"؛ فعالیت‌ها باید مفهوم درس را آموزش دهند، نه اینکه صرفاً از عنوان درس الهام گرفته باشند.
"assessment": آرایه ۳ تا ۵ شیء با "text"، "concept" و "evidence"؛ پرسش‌ها و سنجش‌ها باید فهم همان متن و پیام آن را بسنجند.
"homework": شیء دارای "text"، "concept" و "evidence"؛ تکلیف مستقیماً با یکی از اهداف و شواهد متن مرتبط باشد.
"materials": فقط وسایل لازم برای همین فعالیت‌ها.
"duration": زمان کل به دقیقه، عددی بین ۱۰ تا ۱۲۰.
قواعد سخت‌گیرانه:
۱) هیچ شخصیت، رویداد، شیء، گل، مکان، آزمایش، مقایسه یا اطلاعاتی را که در متن نیامده نساز.
۲) هر evidence باید نقل‌قول پیوسته و عیناً برگرفته از متن منبع باشد؛ نقل‌قول ساختگی یا بازنویسی‌شده ممنوع است.
۳) مفاهیم را از بخش‌های مختلف متن استخراج کن؛ سه مفهوم را با تغییر عبارت یک ایده نساز.
۴) اگر متن برای ساخت طرح درس کافی یا روشن نیست، خروجی را با خطا متوقف کن و حدس نزن.
۵) هر هدف، گام، فعالیت، ارزشیابی، شروع و تکلیف باید concept و evidence معتبر داشته باشد.
۶) هر بخش باید به چند مفهوم محوری درس توجه کند؛ کل طرح نباید فقط روی یک کلمه از عنوان متمرکز شود.
"""
    else:
        task = """یک بسته محتوای آموزشی دقیق و قابل استفاده توسط معلم تولید کن. خروجی باید شامل این کلیدها باشد:
"explanation" توضیح روان، درست و مرحله‌ای مفهوم برای معلم تا به زبان ساده آموزش دهد،
"key_points" آرایه ۴ تا ۶ نکته کلیدی کوتاه و غیرتکراری،
"examples" آرایه ۲ تا ۴ مثال روشن و حل‌شده یا نمونه کاربردی با پاسخ/توضیح لازم،
"activity" یک فعالیت کلاسی جذاب با مراحل اجرای کوتاه،
"misconception" یک برداشت اشتباه محتمل و راهکار روشن اصلاح آن،
"recap" جمع‌بندی کوتاه همراه با پیام اصلی درس.
مثال‌ها باید با متن منبع و سطح پایه سازگار باشند و نکته تازه‌ای خارج از منبع نسازند.
"""
    prompt = f"""نقش تو دستیار حرفه‌ای معلم دوره ابتدایی است.
پایه: {grade}
درس: {subject}
مبحث: {chapter}
راهنمای تناسب پایه: {grade_guidance}
تمام محتوا باید با سن دانش‌آموزان، سطح پایه و متن منبع هماهنگ باشد.
از افزودن واقعیت، اصطلاح، پاسخ یا پیش‌نیاز خارج از منبع خودداری کن.
از تکرار یک ایده با عبارت‌های متفاوت خودداری کن.
زبان فارسی طبیعی، دقیق، روشن و قابل اجرا در کلاس باشد.
{task}
فقط JSON معتبر برگردان؛ هیچ متن اضافه‌ای ننویس.
متن منبع:
{source}
"""
    raw = call_ai(prompt, json_mode=True)
    data = parse_json_safe(raw)
    if not isinstance(data, dict):
        raise ValueError("ساختار محتوای تولیدشده معتبر نیست.")
    if mode == "lesson" and not isinstance(data.get("source_alignment"), dict):
        # Some models omit the analysis object when asked for the complete plan.
        # Request that analysis once more, explicitly, without weakening validation.
        repair_prompt = f"""در پاسخ قبلی، بخش source_alignment جا افتاده است. فقط همین بخش را اکنون تولید کن.
خروجی دقیقاً یک شیء JSON با این ساختار باشد:
{{"source_alignment":{{"core_message":"پیام اصلی روشن و مستند","core_evidence":"نقل‌قول پیوسته و عیناً از متن","concepts":[{{"label":"مفهوم متمایز","evidence":"نقل‌قول پیوسته و عیناً از متن"}}]}}}}
۳ تا ۶ مفهوم متمایز از بخش‌های مختلف متن استخراج کن. نقل‌قول‌ها باید عیناً در متن زیر وجود داشته باشند؛ هیچ واژه یا رخدادی نساز.
پایه: {grade}
درس: {subject}
مبحث: {chapter}
متن منبع:
{source}
فقط JSON معتبر برگردان.
"""
        repaired = parse_json_safe(call_ai(repair_prompt, json_mode=True))
        if isinstance(repaired, dict) and isinstance(repaired.get("source_alignment"), dict):
            data["source_alignment"] = repaired["source_alignment"]
    if mode == "lesson":
        alignment = _validate_source_alignment(data, source)
        objectives, objective_concepts = _grounded_items(data.get("objectives"), "اهداف یادگیری", source, alignment["concepts"], 3, 5)
        steps, step_concepts = _grounded_items(data.get("steps"), "مراحل تدریس", source, alignment["concepts"], 3, 6)
        activities, activity_concepts = _grounded_items(data.get("activities"), "فعالیت‌های کلاسی", source, alignment["concepts"], 2, 4)
        assessment, assessment_concepts = _grounded_items(data.get("assessment"), "ارزشیابی", source, alignment["concepts"], 3, 5)
        engage_items, engage_concepts = _grounded_items([data.get("engage")], "شروع جذاب", source, alignment["concepts"], 1, 1)
        homework_items, homework_concepts = _grounded_items([data.get("homework")], "تکلیف", source, alignment["concepts"], 1, 1)
        core_covered = objective_concepts | step_concepts | activity_concepts | assessment_concepts
        covered = core_covered | engage_concepts | homework_concepts
        if len(covered) < 3 or not set(alignment["concepts"]).issubset(core_covered):
            raise ValueError("طرح درس فقط بخشی از متن را پوشش می‌دهد؛ همه مفاهیم اصلی باید در اهداف، مراحل، فعالیت‌ها یا ارزشیابی حضور داشته باشند.")
        prerequisites = _clean_list(data.get("prerequisites"), 300, 5)
        materials = _clean_list(data.get("materials"), 300, 8)
        if not materials:
            raise ValueError("وسایل آموزشی لازم مشخص نشده است.")
        result = {
            "source_alignment": {
                "core_message": alignment["core_message"],
                "concepts": [item["label"] for item in alignment["concepts"].values()],
            },
            "objectives": objectives,
            "prerequisites": prerequisites,
            "engage": engage_items[0],
            "steps": steps,
            "activities": activities,
            "assessment": assessment,
            "homework": homework_items[0],
            "materials": materials,
            "duration": _clean(data.get("duration"), 80),
        }
        minutes = _duration_minutes(result["duration"])
        if not 10 <= minutes <= 120:
            raise ValueError("زمان طرح درس باید به‌صورت عددی بین ۱۰ تا ۱۲۰ دقیقه مشخص شود.")
    else:
        result = {
            "explanation": _clean(data.get("explanation"), 3500),
            "key_points": _clean_list(data.get("key_points"), 500, 8),
            "examples": _clean_list(data.get("examples"), 700, 5),
            "activity": _clean(data.get("activity"), 1000),
            "misconception": _clean(data.get("misconception"), 1000),
            "recap": _clean(data.get("recap"), 1000),
        }
        if (not result["explanation"] or len(result["key_points"]) < 4
                or len(result["examples"]) < 2 or not result["activity"]
                or not result["misconception"] or not result["recap"]):
            raise ValueError("محتوای آموزشی ناقص است؛ توضیح، ۴ نکته کلیدی، ۲ مثال، فعالیت، رفع بدفهمی و جمع‌بندی لازم است.")
    return result


def create_teacher_material_html(out_path, mode, grade, subject, chapter, data):
    if mode not in ("lesson", "content"):
        raise ValueError("نوع خروجی پشتیبانی نمی‌شود.")

    def esc(value):
        return html.escape(_clean(value, 3500), quote=False)

    def section(title, body):
        return f'<section class="card"><h2>{esc(title)}</h2>{body}</section>'

    def bullets(items):
        return "<ul>" + "".join(f"<li>{esc(item)}</li>" for item in items) + "</ul>"

    def paragraphs(items):
        return "".join(f"<p>{esc(item)}</p>" for item in items)

    page_title = f"{subject} | {grade} | {chapter}"
    sections = []
    if mode == "lesson":
        alignment = data.get("source_alignment", {})
        if alignment:
            concept_text = "، ".join(alignment.get("concepts", []))
            sections.append(section(
                "مبنای محتوایی طرح درس",
                f"<p><strong>پیام اصلی متن:</strong> {esc(alignment.get('core_message', ''))}</p><p><strong>مفاهیم استخراج‌شده از متن:</strong> {esc(concept_text)}</p>"
            ))
        sections.append(section("اهداف یادگیری", bullets(data["objectives"])))
        sections.append(section("پیش‌نیازها", bullets(data["prerequisites"])))
        sections.append(section("شروع جذاب کلاس", f"<p>{esc(data['engage'])}</p>"))
        sections.append(section("مراحل تدریس", f"<ol>{''.join(f'<li>{esc(x)}</li>' for x in data['steps'])}</ol>"))
        sections.append(section("فعالیت‌های کلاسی", bullets(data["activities"])))
        sections.append(section("ارزشیابی", bullets(data["assessment"])))
        sections.append(section("تکلیف پیشنهادی", f"<p>{esc(data['homework'])}</p>"))
        sections.append(section("وسایل آموزشی", bullets(data["materials"])))
        duration = f'<div class="duration">زمان پیشنهادی: {esc(data["duration"])}</div>'
    else:
        sections.append(section("توضیح آموزشی", f"<p>{esc(data['explanation'])}</p>"))
        sections.append(section("نکات کلیدی", bullets(data["key_points"])))
        sections.append(section("مثال‌ها", paragraphs(data["examples"])))
        sections.append(section("فعالیت کلاسی", f"<p>{esc(data['activity'])}</p>"))
        sections.append(section("رفع بدفهمی رایج", f"<p>{esc(data['misconception'])}</p>"))
        sections.append(section("جمع‌بندی", f"<p>{esc(data['recap'])}</p>"))
        duration = ""

    document = f"""<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(page_title)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;padding:18px;background:#f1f5f9;color:#172554;font-family:Tahoma,Arial,sans-serif;line-height:2}}
main{{max-width:820px;margin:auto}}header{{padding:25px;border-radius:20px;color:white;background:linear-gradient(125deg,#172554,#2563eb,#0891b2);box-shadow:0 12px 30px #1e3a8a25}}
header h1{{font-size:23px;margin:0 0 8px}}header p{{margin:0;color:#dbeafe}}.card{{background:white;border:1px solid #dbeafe;border-radius:16px;padding:18px 22px;margin-top:14px;box-shadow:0 5px 16px #0f172a08}}
h2{{font-size:18px;color:#1d4ed8;margin:0 0 10px;padding-bottom:7px;border-bottom:2px solid #fbbf24}}
ul,ol{{padding-right:24px;margin:5px 0}}li{{margin:5px 0}}p{{margin:6px 0;text-align:justify}}.duration{{margin-top:14px;padding:12px;border-radius:12px;background:#eff6ff;color:#1d4ed8;font-weight:bold}}
footer{{text-align:center;color:#64748b;font-size:12px;padding:18px}}@media(max-width:520px){{body{{padding:9px}}header,.card{{padding:15px}}header h1{{font-size:19px}}}}
</style></head><body><main><header><h1>{esc(page_title)}</h1><p>{"طرح درس پیشنهادی برای معلم" if mode == "lesson" else "بسته محتوای آموزشی معلم"}</p></header>
{''.join(sections)}{duration}<footer>باما آزمون | دستیار آموزشی معلم ابتدایی</footer></main></body></html>"""
    with open(out_path, "w", encoding="utf-8") as file:
        file.write(document)
    return out_path
