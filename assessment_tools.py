# -*- coding: utf-8 -*-
"""Teacher-reviewed descriptive assessment suggestions for primary grades."""
import html


LEVELS = ("خیلی خوب", "خوب", "قابل قبول", "نیازمند تلاش بیشتر")


def generate_descriptive_assessment(grade, subject, topic, evidence, call_ai, parse_json_safe):
    evidence = str(evidence or "").strip()[:5000]
    if len(evidence) < 20:
        raise ValueError("شواهد یادگیری کافی نیست؛ پاسخ‌ها، عملکرد یا مشاهده‌های آموزشی را دقیق‌تر بنویسید.")
    prompt = f"""تو دستیار ارزشیابی توصیفی معلم دوره ابتدایی هستی.
پایه: {grade}
درس: {subject}
مبحث: {topic}
شواهد واقعی یادگیری که معلم ثبت کرده است:
{evidence}

فقط بر اساس شواهد بالا پیشنهاد بده؛ هیچ عملکرد یا خطایی را حدس نزن.
سطح پیشنهادی باید دقیقاً یکی از این چهار مورد باشد:
خیلی خوب، خوب، قابل قبول، نیازمند تلاش بیشتر.
اگر شواهد برای تعیین سطح کافی نیست، مقدار level را «شواهد ناکافی» بگذار و در feedback توضیح بده چه اطلاعاتی لازم است.
بازخورد باید محترمانه، توصیفی، مشخص و قابل فهم برای خانواده باشد.
نقاط قوت و نیازهای آموزشی را از هم جدا کن. تمرین جبرانی کوتاه و قابل اجرا پیشنهاد بده.
تصمیم نهایی و ثبت هر سطح فقط با تأیید معلم است.
خروجی فقط JSON معتبر:
{{"level":"یکی از سطوح یا شواهد ناکافی","strengths":["..."],"needs":["..."],"feedback":"...","practice":["..."],"teacher_review":"مواردی که معلم پیش از ثبت باید بررسی کند"}}
"""
    raw = call_ai(prompt, json_mode=True)
    data = parse_json_safe(raw)
    if not isinstance(data, dict):
        raise ValueError("ساختار ارزشیابی تولیدشده معتبر نیست.")
    level = str(data.get("level", "")).strip()
    if level not in LEVELS and level != "شواهد ناکافی":
        raise ValueError("سطح توصیفی تولیدشده معتبر نیست.")
    def clean_list(key):
        values = data.get(key, [])
        if not isinstance(values, list):
            return []
        return [str(x).strip()[:400] for x in values if str(x).strip()][:6]

    result = {
        "level": level,
        "strengths": clean_list("strengths"),
        "needs": clean_list("needs"),
        "feedback": str(data.get("feedback", "")).strip()[:1800],
        "practice": clean_list("practice"),
        "teacher_review": str(data.get("teacher_review", "")).strip()[:1000],
    }
    if not result["feedback"] or (level != "شواهد ناکافی" and not result["strengths"]):
        raise ValueError("بازخورد ارزشیابی ناقص است.")
    return result


def create_assessment_html(out_path, grade, subject, topic, data):
    def esc(value):
        return html.escape(str(value or "").strip()[:1800], quote=False)

    def list_html(items):
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>"

    level_class = "pending" if data["level"] == "شواهد ناکافی" else "level"
    page = f"""<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>پیشنهاد ارزشیابی توصیفی</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;padding:18px;background:#f1f5f9;color:#172554;font-family:Tahoma,Arial,sans-serif;line-height:2}}
main{{max-width:760px;margin:auto}}header{{padding:23px;border-radius:20px;color:white;background:linear-gradient(125deg,#172554,#2563eb,#0891b2)}}
header h1{{margin:0 0 8px;font-size:22px}}header p{{margin:0;color:#dbeafe}}section{{background:#fff;border:1px solid #dbeafe;border-radius:15px;padding:17px 20px;margin-top:13px}}
h2{{font-size:17px;color:#1d4ed8;margin:0 0 8px;border-bottom:2px solid #fbbf24;padding-bottom:7px}}ul{{padding-right:23px;margin:5px 0}}li{{margin:5px 0}}
.level{{display:inline-block;background:#ecfdf5;color:#065f46;padding:8px 18px;border-radius:12px;font-weight:bold;font-size:19px}}
.pending{{display:inline-block;background:#fff7ed;color:#9a3412;padding:8px 18px;border-radius:12px;font-weight:bold}}
.notice{{background:#fff7ed;border-color:#fed7aa;color:#9a3412;font-weight:bold}}footer{{text-align:center;color:#64748b;font-size:12px;margin:20px}}
@media(max-width:520px){{body{{padding:9px}}header,section{{padding:14px}}header h1{{font-size:19px}}}}
</style></head><body><main><header><h1>ارزشیابی توصیفی | {esc(subject)}</h1><p>{esc(grade)} ـ {esc(topic)}</p></header>
<section><h2>سطح پیشنهادی</h2><span class="{level_class}">{esc(data["level"])}</span></section>
<section><h2>نقاط قوت مشاهده‌شده</h2>{list_html(data["strengths"])}</section>
<section><h2>زمینه‌های نیازمند تقویت</h2>{list_html(data["needs"])}</section>
<section><h2>بازخورد پیشنهادی</h2><p>{esc(data["feedback"])}</p></section>
<section><h2>تمرین‌های پیشنهادی</h2>{list_html(data["practice"])}</section>
<section><h2>یادداشت برای معلم</h2><p>{esc(data["teacher_review"])}</p></section>
<section class="notice">این خروجی صرفاً پیشنهاد هوشمند است. بررسی شواهد، انتخاب سطح نهایی و ثبت آن فقط با تأیید معلم انجام می‌شود.</section>
<footer>باما آزمون | دستیار آموزشی معلم ابتدایی</footer></main></body></html>"""
    with open(out_path, "w", encoding="utf-8") as file:
        file.write(page)
    return out_path
