import json
import tempfile
import unittest
from pathlib import Path

from teacher_tools import create_teacher_material_html, generate_teacher_material


class TeacherToolsTests(unittest.TestCase):
    def generate(self, mode, payload):
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            self.assertIn("دوره ابتدایی", prompt)
            return json.dumps(payload, ensure_ascii=False)
        return generate_teacher_material(mode, "پایه سوم دبستان", "علوم", "آب", "متن منبع", fake_ai, json.loads)

    def test_generates_structured_lesson_plan(self):
        payload = {
            "objectives": ["هدف اول", "هدف دوم"],
            "prerequisites": ["پیش‌نیاز"],
            "engage": "شروع جذاب",
            "steps": ["گام اول", "گام دوم"],
            "activities": ["فعالیت گروهی"],
            "assessment": ["پرسش پایانی"],
            "homework": "تکلیف کوتاه",
            "materials": ["تصویر"],
            "duration": "۴۵ دقیقه"
        }
        data = self.generate("lesson", payload)
        self.assertEqual(len(data["objectives"]), 2)
        self.assertEqual(len(data["steps"]), 2)

    def test_generates_teaching_content(self):
        payload = {
            "explanation": "توضیح مفهوم",
            "key_points": ["نکته اول", "نکته دوم"],
            "examples": ["نمونه اول"],
            "activity": "فعالیت کلاسی",
            "misconception": "برداشت نادرست",
            "recap": "جمع‌بندی"
        }
        data = self.generate("content", payload)
        self.assertEqual(data["explanation"], "توضیح مفهوم")
        self.assertTrue(data["activity"])

    def test_rejects_incomplete_lesson_plan(self):
        with self.assertRaisesRegex(ValueError, "طرح درس ناقص"):
            self.generate("lesson", {"objectives": ["هدف"], "steps": [], "engage": "", "assessment": []})

    def test_html_escapes_generated_text(self):
        data = {
            "explanation": "<script>alert(1)</script>",
            "key_points": ["نکته اول", "نکته دوم"],
            "examples": ["مثال"],
            "activity": "فعالیت",
            "misconception": "بدفهمی",
            "recap": "جمع‌بندی"
        }
        data = self.generate("content", data)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "content.html"
            create_teacher_material_html(str(output), "content", "پایه سوم", "علوم", "آب", data)
            result = output.read_text(encoding="utf-8")
        self.assertNotIn("<script>alert(1)</script>", result)
        self.assertIn("&lt;script&gt;", result)


if __name__ == "__main__":
    unittest.main()
