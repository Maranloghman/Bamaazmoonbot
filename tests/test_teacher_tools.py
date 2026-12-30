import json
import tempfile
import unittest
from pathlib import Path

from teacher_tools import create_teacher_material_html, generate_teacher_material


class TeacherToolsTests(unittest.TestCase):
    def generate(self, mode, payload, grade="پایه سوم دبستان"):
        captured = {}
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            self.assertIn("دوره ابتدایی", prompt)
            captured["prompt"] = prompt
            return json.dumps(payload, ensure_ascii=False)
        result = generate_teacher_material(
            mode, grade, "علوم", "آب", "متن منبع", fake_ai, json.loads
        )
        return result, captured["prompt"]

    def lesson_payload(self):
        return {
            "objectives": ["دانش‌آموز چرخه آب را توضیح می‌دهد", "دانش‌آموز تبخیر را تعریف می‌کند", "دانش‌آموز مراحل را مرتب می‌کند"],
            "prerequisites": ["آشنایی با حالت‌های آب"],
            "engage": "شروع جذاب",
            "steps": ["گام اول", "گام دوم", "گام سوم"],
            "activities": ["فعالیت گروهی", "آزمایش ساده"],
            "assessment": ["پرسش اول", "پرسش دوم", "مشاهده عملکرد"],
            "homework": "تکلیف کوتاه",
            "materials": ["تصویر"],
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

    def test_generates_complete_grade_appropriate_lesson_plan(self):
        data, prompt = self.generate("lesson", self.lesson_payload(), "پایه دوم دبستان")
        self.assertEqual(len(data["objectives"]), 3)
        self.assertIn("پایه اول و دوم", prompt)
        self.assertIn("قابل سنجش", prompt)

    def test_generates_teaching_content_with_examples_and_key_points(self):
        data, prompt = self.generate("content", self.content_payload(), "پایه ششم دبستان")
        self.assertEqual(len(data["key_points"]), 4)
        self.assertEqual(len(data["examples"]), 2)
        self.assertIn("پایه پنجم و ششم", prompt)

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
