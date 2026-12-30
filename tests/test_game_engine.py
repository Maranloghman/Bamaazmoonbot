import json
import tempfile
import unittest
from pathlib import Path

from game_engine import create_game_html, generate_game_package


def sample_game():
    missions = [
        {"title": "وصل کن", "story": "داستان", "type": "match", "instruction": "جفت‌ها را وصل کن",
         "pairs": [{"left": "آب", "right": "مایع"}, {"left": "خورشید", "right": "ستاره"}, {"left": "زمین", "right": "سیاره"}]},
        {"title": "مرتب کن", "story": "داستان", "type": "order", "instruction": "مرتب کن",
         "items": ["اول", "دوم", "سوم", "چهارم"], "answer": ["اول", "دوم", "سوم", "چهارم"]},
        {"title": "دسته‌بندی", "story": "داستان", "type": "classify", "instruction": "دسته‌بندی کن",
         "categories": [{"name": "گروه الف", "items": ["یک", "دو"]}, {"name": "گروه ب", "items": ["سه", "چهار"]}]},
        {"title": "معما", "story": "داستان", "type": "puzzle", "instruction": "رمز را پیدا کن", "clue": "یک معما", "answer": "پاسخ"},
        {"title": "وصل کن ۲", "story": "داستان", "type": "match", "instruction": "جفت‌ها را وصل کن",
         "pairs": [{"left": "کتاب", "right": "خواندن"}, {"left": "مداد", "right": "نوشتن"}, {"left": "توپ", "right": "بازی"}]},
    ]
    return {"story_title": "ماجراجویی دانایی", "guide": "راهنما", "intro": "شروع کن", "missions": missions}


class GameEngineTests(unittest.TestCase):
    def generate(self, payload):
        def fake_ai(prompt, json_mode=False):
            self.assertTrue(json_mode)
            self.assertIn("نه آزمون", prompt)
            return json.dumps(payload, ensure_ascii=False)
        return generate_game_package("پایه سوم", "علوم", "آب", "متن آموزشی", fake_ai, json.loads)

    def test_valid_game_has_five_varied_missions(self):
        game = self.generate(sample_game())
        self.assertEqual(len(game["missions"]), 5)
        self.assertGreaterEqual(len({m["type"] for m in game["missions"]}), 3)

    def test_rejects_game_with_only_one_activity_type(self):
        payload = sample_game()
        for mission in payload["missions"]:
            mission.clear()
            mission.update({
                "title": "وصل کن", "story": "داستان", "type": "match",
                "instruction": "جفت‌ها را وصل کن",
                "pairs": [{"left": "الف", "right": "یک"}, {"left": "ب", "right": "دو"}, {"left": "ج", "right": "سه"}]
            })
        with self.assertRaisesRegex(ValueError, "۳ نوع فعالیت"):
            self.generate(payload)

    def test_html_contains_real_interaction_handlers(self):
        game = self.generate(sample_game())
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "game.html"
            create_game_html(str(output), "پایه سوم", "علوم", "آب", game)
            html = output.read_text(encoding="utf-8")
        self.assertIn("function drawMatch", html)
        self.assertIn("function drawOrder", html)
        self.assertIn("پاک کردن ترتیب و تلاش دوباره", html)
        self.assertIn("function drawClassify", html)
        self.assertIn("function drawPuzzle", html)
        self.assertIn("ماجراجویی دانایی", html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('role="progressbar"', html)
        self.assertIn("prefers-reduced-motion", html)
        self.assertIn("این دو مورد با هم جور نیستند", html)


if __name__ == "__main__":
    unittest.main()
