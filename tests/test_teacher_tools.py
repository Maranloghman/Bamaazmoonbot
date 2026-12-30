import json
import tempfile
import unittest
from pathlib import Path

from teacher_tools import create_teacher_material_html, generate_teacher_material


class TeacherToolsTests(unittest.TestCase):
    def source_text(self):
        return (
            "باد می‌وزد و صدای باران را می‌شنوم. "
            "دریا و درخت و پرهای رنگارنگ پرندگان را می‌بینم. "
            "بوی نرگس و یاس و نان برشته را حس می‌کنم. "
            "اما تو را نمی‌بینم و نمی‌شنوم؛ تو عزیزترین غایبی و خدا کند که بیایی."
        )

    def generate(self, mode, payload, grade="پایه سوم دبستان", source=None):
        captured = {}
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            self.assertIn("دوره ابتدایی", prompt)
            captured["prompt"] = prompt
            return json.dumps(payload, ensure_ascii=False)
        result = generate_teacher_material(
            mode, grade, "فارسی", "بوی نرگس", source or self.source_text(), fake_ai, json.loads
        )
        return result, captured["prompt"]

    def item(self, text, concept, evidence):
        return {"text": text, "concept": concept, "evidence": evidence}

    def lesson_payload(self):
        sound = "باد می‌وزد و صدای باران را می‌شنوم."
        sight = "دریا و درخت و پرهای رنگارنگ پرندگان را می‌بینم."
        scent = "بوی نرگس و یاس و نان برشته را حس می‌کنم."
        waiting = "اما تو را نمی‌بینم و نمی‌شنوم؛ تو عزیزترین غایبی و خدا کند که بیایی."
        return {
            "source_alignment": {
                "core_message": "متن از زیبایی‌های طبیعت و دلتنگی برای شخص غایب و امید به آمدن او سخن می‌گوید.",
                "core_evidence": waiting,
                "concepts": [
                    {"label": "صدای طبیعت", "evidence": sound},
                    {"label": "دریا و درخت", "evidence": sight},
                    {"label": "بوی گل‌ها", "evidence": scent},
                    {"label": "غایب", "evidence": waiting},
                ],
            },
            "objectives": [
                self.item("دانش‌آموز صدای باران را از متن پیدا می‌کند.", "صدای طبیعت", sound),
                self.item("دانش‌آموز دریا و درخت را از متن نام می‌برد.", "دریا و درخت", sight),
                self.item("دانش‌آموز واژه غایب را از متن توضیح می‌دهد.", "غایب", waiting),
            ],
            "prerequisites": ["توانایی خواندن جمله‌های کوتاه"],
            "engage": self.item("معلم از دانش‌آموز می‌خواهد صداهای توصیف‌شده در متن را پیدا کند.", "صدای طبیعت", sound),
            "steps": [
                self.item("دانش‌آموز بند مربوط به صداها را می‌خواند.", "صدای طبیعت", sound),
                self.item("دانش‌آموز دریا و درخت را در متن پیدا می‌کند.", "دریا و درخت", sight),
                self.item("کلاس درباره واژه غایب و پیام پایانی گفت‌وگو می‌کند.", "غایب", waiting),
            ],
            "activities": [
                self.item("گروه‌ها صدا، دریا و درخت، و بوهای متن را در جدول ثبت می‌کنند.", "صدای طبیعت", sound),
                self.item("دانش‌آموزان پیام متن درباره غایب را با جمله‌ای از متن توضیح می‌دهند.", "غایب", waiting),
                self.item("دانش‌آموزان بوی نرگس و یاس را از متن پیدا می‌کنند.", "بوی گل‌ها", scent),
            ],
            "assessment": [
                self.item("دو صدای متن را نام ببر.", "صدای طبیعت", sound),
                self.item("دریا و درخت در متن چه هستند؟", "دریا و درخت", sight),
                self.item("واژه غایب در پایان متن به چه کسی اشاره دارد؟", "غایب", waiting),
            ],
            "homework": self.item("یک جمله درباره بوی نرگس از متن انتخاب کن و آن را توضیح بده.", "بوی گل‌ها", scent),
            "materials": ["کتاب فارسی", "تخته و ماژیک"],
            "duration": "۴۵ دقیقه"
        }

    def content_payload(self):
        return {
            "explanation": "توضیح مفهوم",
            "key_points": ["نکته اول", "نکته دوم", "نکته سوم", "نکته چهارم"],
            "examples": ["نمونه اول", "نمونه دوم"],
            "activity": "فعالیت کلاسی",
            "misconception": "برداشت نادرست",
            "recap": "جمع‌بندی"
        }

    def test_retries_once_when_model_omits_source_alignment(self):
        payload = self.lesson_payload()
        responses = [
            {key: value for key, value in payload.items() if key != "source_alignment"},
            {"source_alignment": payload["source_alignment"]},
        ]
        calls = []
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            calls.append(prompt)
            return json.dumps(responses.pop(0), ensure_ascii=False)

        data = generate_teacher_material(
            "lesson", "پایه سوم دبستان", "فارسی", "بوی نرگس",
            self.source_text(), fake_ai, json.loads
        )
        self.assertEqual(len(calls), 2)
        self.assertIn("فقط همین بخش را اکنون تولید کن", calls[1])
        self.assertEqual(len(data["source_alignment"]["concepts"]), 4)

    def test_rejects_invalid_source_alignment_from_repair_response(self):
        payload = self.lesson_payload()
        invalid_alignment = {
            "source_alignment": {
                "core_message": "این پیام درباره موضوعی خارج از متن است و شاهد معتبر ندارد.",
                "core_evidence": "این جمله در متن منبع وجود ندارد.",
                "concepts": [
                    {"label": "مفهوم اول", "evidence": "این جمله در متن منبع وجود ندارد."},
                    {"label": "مفهوم دوم", "evidence": "این جمله در متن منبع وجود ندارد."},
                    {"label": "مفهوم سوم", "evidence": "این جمله در متن منبع وجود ندارد."},
                ],
            }
        }
        responses = [
            {key: value for key, value in payload.items() if key != "source_alignment"},
            invalid_alignment,
        ]

        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            return json.dumps(responses.pop(0), ensure_ascii=False)

        with self.assertRaisesRegex(ValueError, "عیناً در متن منبع پیدا نشد"):
            generate_teacher_material(
                "lesson", "پایه سوم دبستان", "فارسی", "بوی نرگس",
                self.source_text(), fake_ai, json.loads
            )

    def test_does_not_retry_when_source_alignment_is_present_but_invalid(self):
        payload = self.lesson_payload()
        payload["source_alignment"]["core_evidence"] = "این عبارت در متن وجود ندارد."
        calls = []

        def fake_ai(prompt, json_mode=False):
            calls.append(prompt)
            return json.dumps(payload, ensure_ascii=False)

        with self.assertRaisesRegex(ValueError, "عیناً در متن منبع پیدا نشد"):
            generate_teacher_material(
                "lesson", "پایه سوم دبستان", "فارسی", "بوی نرگس",
                self.source_text(), fake_ai, json.loads
            )
        self.assertEqual(len(calls), 1)

    def test_generates_complete_grade_appropriate_lesson_plan(self):
        data, prompt = self.generate("lesson", self.lesson_payload(), "پایه دوم دبستان")
        self.assertEqual(len(data["objectives"]), 3)
        self.assertIn("پایه اول و دوم", prompt)
        self.assertIn("قابل سنجش", prompt)
        self.assertIn("عنوان درس فقط شناسه است", prompt)
        self.assertEqual(len(data["source_alignment"]["concepts"]), 4)

    def test_generates_teaching_content_with_examples_and_key_points(self):
        data, prompt = self.generate("content", self.content_payload(), "پایه ششم دبستان")
        self.assertEqual(len(data["key_points"]), 4)
        self.assertEqual(len(data["examples"]), 2)
        self.assertIn("پایه پنجم و ششم", prompt)

    def test_rejects_evidence_not_present_in_source(self):
        payload = self.lesson_payload()
        payload["activities"][0]["evidence"] = "بوی رز و لاله را با هم مقایسه می‌کنیم."
        with self.assertRaisesRegex(ValueError, "عیناً در متن منبع پیدا نشد"):
            self.generate("lesson", payload)

    def test_rejects_new_objects_even_when_item_mentions_a_real_lesson_word(self):
        payload = self.lesson_payload()
        payload["activities"][0] = self.item(
            "دانش‌آموز بوی نرگس را با رز و لاله مقایسه می‌کند.",
            "بوی گل‌ها",
            "بوی نرگس و یاس و نان برشته را حس می‌کنم.",
        )
        with self.assertRaisesRegex(ValueError, "خارج از متن منبع"):
            self.generate("lesson", payload)

    def test_rejects_plan_that_covers_only_one_core_concept(self):
        payload = self.lesson_payload()
        for key in ("objectives", "steps", "activities", "assessment"):
            for item in payload[key]:
                item["concept"] = "صدای طبیعت"
                item["evidence"] = "باد می‌وزد و صدای باران را می‌شنوم."
                item["text"] = "دانش‌آموز صدای باران را از متن پیدا می‌کند."
        payload["engage"]["concept"] = "صدای طبیعت"
        payload["engage"]["evidence"] = "باد می‌وزد و صدای باران را می‌شنوم."
        payload["homework"]["concept"] = "صدای طبیعت"
        payload["homework"]["evidence"] = "باد می‌وزد و صدای باران را می‌شنوم."
        payload["homework"]["text"] = "دانش‌آموز صدای باران را از متن پیدا می‌کند."
        with self.assertRaisesRegex(ValueError, "فقط بخشی از متن"):
            self.generate("lesson", payload)

    def test_rejects_title_only_or_too_short_source(self):
        with self.assertRaisesRegex(ValueError, "عنوان درس به‌تنهایی"):
            self.generate("lesson", self.lesson_payload(), source="بوی نرگس")

    def test_rejects_source_from_a_different_chapter(self):
        wrong_source = (
            "عددهای ریاضی را با هم جمع می‌کنیم و برای پیدا کردن پاسخ از روش‌های گوناگون استفاده می‌کنیم. "
            "دانش‌آموزان مسئله‌ها را حل می‌کنند و نتیجه را در دفتر می‌نویسند. "
            "این تمرین برای یادگیری جمع و تفریق عددها طراحی شده است."
        )
        with self.assertRaisesRegex(ValueError, "عنوان مبحث انتخاب‌شده هم‌خوان نیست"):
            self.generate("lesson", self.lesson_payload(), source=wrong_source)

    def test_rejects_incomplete_lesson_plan(self):
        payload = self.lesson_payload()
        payload["steps"] = ["فقط یک گام"]
        with self.assertRaisesRegex(ValueError, "طرح درس ناقص"):
            self.generate("lesson", payload)

    def test_rejects_invalid_duration(self):
        payload = self.lesson_payload()
        payload["duration"] = "چند دقیقه"
        with self.assertRaisesRegex(ValueError, "زمان طرح درس"):
            self.generate("lesson", payload)

    def test_rejects_content_without_enough_examples(self):
        payload = self.content_payload()
        payload["examples"] = ["فقط یک مثال"]
        with self.assertRaisesRegex(ValueError, "محتوای آموزشی ناقص"):
            self.generate("content", payload)

    def test_non_list_fields_do_not_turn_into_character_lists(self):
        payload = self.lesson_payload()
        payload["objectives"] = "این یک رشته است"
        with self.assertRaisesRegex(ValueError, "طرح درس ناقص"):
            self.generate("lesson", payload)

    def test_html_escapes_generated_text(self):
        payload = self.content_payload()
        payload["explanation"] = "<script>alert(1)</script>"
        data, _ = self.generate("content", payload)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "content.html"
            create_teacher_material_html(str(output), "content", "پایه سوم", "علوم", "آب", data)
            result = output.read_text(encoding="utf-8")
        self.assertNotIn("<script>alert(1)</script>", result)
        self.assertIn("&lt;script&gt;", result)


if __name__ == "__main__":
    unittest.main()
