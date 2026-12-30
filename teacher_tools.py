# -*- coding: utf-8 -*-
"""Teacher-facing lesson plan and learning-content generation."""
import html
import json


def _clean(value, limit=1200):
    return str(value or "").strip()[:limit]


def generate_teacher_material(mode, grade, subject, chapter, source_text, call_ai, parse_json_safe):
    if mode not in ("lesson", "content"):
        raise ValueError("نوع محتوای آموزشی پشتیبانی نمی‌شود.")
    source = _clean(source_text, 6500)
    if not source:
        raise ValueError("متن آموزشی این مبحث خالی است.")
    if mode == "lesson":
        task = """یک طرح درس کاربردی برای تدریس همین مبحث تولید کن. خروجی باید شامل این کلیدها باشد:
"objectives" آرایه ۳ تا ۵ هدف قابل سنجش،
"prerequisites" آرایه پیش‌نیازها،
"engage" متن شروع جذاب ۲ تا ۴ دقیقه‌ای،
"steps" آرایه ۳ تا ۶ گام تدریس مرحله‌ای و روشن،
"activities" آرایه ۲ تا ۴ فعالیت کلاسی قابل اجرا،
"assessment" آرایه ۳ تا ۵ پرسش یا روش ارزشیابی حین/پایان تدریس،
"homework" متن تکلیف متناسب،
"materials" آرایه وسایل لازم،
"duration" زمان پیشنهادی به دقیقه.
"""
    else:
        task = """یک بسته محتوای آموزشی قابل استفاده توسط معلم تولید کن. خروجی باید شامل این کلیدها باشد:
"explanation" توضیح روان و مرحله‌ای مفهوم برای معلم تا در کلاس به زبان ساده آموزش دهد،
"key_points" آرایه ۴ تا ۶ نکته کلیدی،
"examples" آرایه ۲ تا ۴ مثال حل‌شده یا نمونه روشن متناسب با درس،
"activity" یک فعالیت کوتاه و جذاب کلاسی،
"misconception" یک برداشت اشتباه رایج و روش اصلاح آن،
"recap" جمع‌بندی کوتاه پایان آموزش.
"""
    prompt = f"""نقش تو دستیار حرفه‌ای معلم دوره ابتدایی است.
پایه: {grade}
درس: {subject}
مبحث: {chapter}
تمام محتوا باید با سن دانش‌آموزان، سطح پایه و متن منبع هماهنگ باشد.
از افزودن واقعیت، اصطلاح یا پیش‌نیاز خارج از منبع خودداری کن.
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
        fields = ("objectives", "prerequisites", "steps", "activities", "assessment", "materials")
        result = {key: [_clean(x, 500) for x in data.get(key, []) if _clean(x, 500)][:8]
                  for key in fields if isinstance(data.get(key), list)}
        for key in fields:
            result.setdefault(key, [])
        result.update({
            "engage": _clean(data.get("engage"), 1000),
            "homework": _clean(data.get("homework"), 1000),
            "duration": _clean(data.get("duration"), 80),
        })
        if len(result["objectives"]) < 2 or len(result["steps"]) < 2 or not result["engage"] or not result["assessment"]:
            raise ValueError("طرح درس ناقص است؛ اهداف، مراحل تدریس، شروع جذاب و ارزشیابی باید کامل باشند.")
    else:
        result = {
            "explanation": _clean(data.get("explanation"), 3500),
            "key_points": [_clean(x, 500) for x in data.get("key_points", []) if _clean(x, 500)][:8],
            "examples": [_clean(x, 700) for x in data.get("examples", []) if _clean(x, 700)][:5],
            "activity": _clean(data.get("activity"), 1000),
            "misconception": _clean(data.get("misconception"), 1000),
            "recap": _clean(data.get("recap"), 1000),
        }
        if not result["explanation"] or len(result["key_points"]) < 2 or not result["activity"]:
            raise ValueError("محتوای آموزشی ناقص است؛ توضیح، نکات کلیدی و فعالیت کلاسی لازم است.")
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
