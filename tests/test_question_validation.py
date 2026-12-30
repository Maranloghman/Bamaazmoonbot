import unittest

from question_validation import (
    has_distinct_options,
    is_answer_index,
    is_supported_question_type,
    is_true_false_answer,
)


class QuestionValidationTests(unittest.TestCase):
    def test_accepts_supported_types(self):
        for value in ("mcq", "tf", "blank", "short", " MCQ "):
            with self.subTest(value=value):
                self.assertTrue(is_supported_question_type(value))

    def test_rejects_unknown_or_malformed_types(self):
        for value in ("essay", "multiple_choice", "", None, 1, [], {}):
            with self.subTest(value=value):
                self.assertFalse(is_supported_question_type(value))

    def test_answer_index_must_be_an_integer_not_a_boolean(self):
        self.assertTrue(is_answer_index(0, 4))
        self.assertTrue(is_answer_index(3, 4))
        for value in (True, False, -1, 4, "1", 1.0, None):
            with self.subTest(value=value):
                self.assertFalse(is_answer_index(value, 4))

    def test_multiple_choice_options_must_be_distinct_and_nonempty(self):
        self.assertTrue(has_distinct_options(["الف", "ب", "ج", "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", "ب ", "د"]))
        self.assertFalse(has_distinct_options(["الف", "", "ج", "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", "ج"]))

    def test_true_false_answer_must_be_integer_zero_or_one(self):
        self.assertTrue(is_true_false_answer(0))
        self.assertTrue(is_true_false_answer(1))
        for value in (True, False, "0", "1", 0.0, 2, None):
            with self.subTest(value=value):
                self.assertFalse(is_true_false_answer(value))


if __name__ == "__main__":
    unittest.main()
