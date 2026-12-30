# -*- coding: utf-8 -*-
"""Teacher-facing lesson plan and learning-content generation."""
import html
import re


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


def generate_teacher_material(mode, grade, subject, chapter, source_text, call_ai, parse_json_safe):
    if mode not in ("lesson", "content"):
        raise ValueError("نوع محتوای آموزشی پشتیبانی نمی‌شود.")
    source = _clean(source_text, 6500)
    if not source:
        raise ValueError("متن آموزشی این مبحث خالی است.")
    grade_guidance = _grade_guidance(grade)
    if mode == "lesson":
        task = """یک طرح درس کاربردی و قابل اجرای معلم تولید کن. خروجی باید شامل این کلیدها باشد:
"objectives" آرایه دقیقاً ۳ تا ۵ هدف یادگیری قابل سنجش؛ هر هدف با فعل رفتاری روشن مانند توضیح می‌دهد، مقایسه می‌کند، حل می‌کند یا دسته‌بندی می‌کند،
"prerequisites" آرایه پیش‌نیازهای ضروری و واقعاً لازم،
"engage" شروع جذاب و قابل اجرای ۲ تا ۴ دقیقه‌ای با سؤال یا موقعیت ملموس،
"steps" آرایه ۳ تا ۶ گام تدریس به ترتیب؛ برای هر گام اقدام معلم و فعالیت دانش‌آموز روشن باشد،
"activities" آرایه ۲ تا ۴ فعالیت کلاسی مشخص با شیوه اجرا و مشارکت دانش‌آموز،
"assessment" آرایه ۳ تا ۵ پرسش یا روش ارزشیابی که مستقیماً اهداف را بسنجد،
"homework" تکلیف کوتاه، روشن و متناسب با زندگی روزمره دانش‌آموز،
"materials" آرایه وسایل واقعاً لازم،
"duration" زمان کل پیشنهادی به دقیقه، عددی بین ۱۰ تا ۱۲۰.
از هدف‌های کلی و غیرقابل سنجش مانند «آشنایی با موضوع» پرهیز کن.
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
    if mode == "lesson":
        result = {
            key: _clean_list(data.get(key), 500, 8)
            for key in ("objectives", "prerequisites", "steps", "activities", "assessment", "materials")
        }
        result.update({
            "engage": _clean(data.get("engage"), 1000),
            "homework": _clean(data.get("homework"), 1000),
            "duration": _clean(data.get("duration"), 80),
        })
        if (len(result["objectives"]) < 3 or len(result["steps"]) < 3
                or len(result["activities"]) < 2 or len(result["assessment"]) < 3
                or not result["engage"] or not result["homework"]
                or not result["materials"]):
            raise ValueError("طرح درس ناقص است؛ حداقل ۳ هدف، ۳ گام، ۲ فعالیت و ۳ مورد ارزشیابی همراه با سایر بخش‌های ضروری لازم است.")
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
