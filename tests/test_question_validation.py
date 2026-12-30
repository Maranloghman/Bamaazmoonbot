import unittest

from question_validation import is_supported_question_type


class QuestionValidationTests(unittest.TestCase):
    def test_accepts_supported_types(self):
        for value in ("mcq", "tf", "blank", "short", " MCQ "):
            with self.subTest(value=value):
                self.assertTrue(is_supported_question_type(value))

    def test_rejects_unknown_or_malformed_types(self):
        for value in ("essay", "multiple_choice", "", None, 1, [], {}):
            with self.subTest(value=value):
                self.assertFalse(is_supported_question_type(value))


if __name__ == "__main__":
    unittest.main()
