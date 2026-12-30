import json
import tempfile
import unittest
from pathlib import Path

from assessment_tools import create_assessment_html, generate_descriptive_assessment


class AssessmentToolsTests(unittest.TestCase):
    def generate(self, payload, evidence="دانش‌آموز مفهوم را توضیح می‌دهد اما در کاربرد آن نیاز به تمرین دارد."):
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            self.assertIn("تصمیم نهایی و ثبت هر سطح فقط با تأیید معلم", prompt)
            return json.dumps(payload, ensure_ascii=False)
        return generate_descriptive_assessment("پایه سوم", "علوم", "آب", evidence, fake_ai, json.loads)

    def test_generates_teacher_reviewed_level_and_feedback(self):
        data = self.generate({
            "level": "خوب",
            "strengths": ["مفهوم اصلی را توضیح می‌دهد"],
            "needs": ["در کاربرد نیازمند تمرین است"],
            "feedback": "پیشرفت خوبی داشته است.",
            "practice": ["تمرین دسته‌بندی انجام دهد"],
            "teacher_review": "پاسخ‌های کلاسی را بررسی کنید"
        })
        self.assertEqual(data["level"], "خوب")
        self.assertTrue(data["strengths"])

    def test_allows_insufficient_evidence_without_forcing_a_level(self):
        data = self.generate({
            "level": "شواهد ناکافی",
            "strengths": [],
            "needs": [],
            "feedback": "برای تعیین سطح، مشاهده بیشتری لازم است.",
            "practice": [],
            "teacher_review": "یک فعالیت عملکردی اجرا شود"
        })
        self.assertEqual(data["level"], "شواهد ناکافی")

    def test_rejects_invalid_level(self):
        with self.assertRaisesRegex(ValueError, "سطح توصیفی"):
            self.generate({
                "level": "عالی", "strengths": ["خوب"], "needs": [],
                "feedback": "بازخورد", "practice": [], "teacher_review": ""
            })

    def test_rejects_short_evidence(self):
        with self.assertRaisesRegex(ValueError, "شواهد یادگیری کافی نیست"):
            self.generate({"level": "خوب"}, evidence="کم")

    def test_html_escapes_teacher_evidence_output(self):
        data = self.generate({
            "level": "خوب", "strengths": ["نکته <script>"],
            "needs": ["نیاز آموزشی"], "feedback": "بازخورد",
            "practice": ["تمرین"], "teacher_review": "تأیید معلم"
        })
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "assessment.html"
            create_assessment_html(str(output), "پایه سوم", "علوم", "آب", data)
            result = output.read_text(encoding="utf-8")
        self.assertNotIn("<script>", result)
        self.assertIn("&lt;script&gt;", result)


if __name__ == "__main__":
    unittest.main()
