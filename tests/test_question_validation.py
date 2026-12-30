import unittest

from question_validation import (
    has_distinct_options,
    is_clear_question_text,
    is_answer_index,
    is_supported_question_type,
    is_true_false_answer,
    question_type_quotas,
    parse_requested_count,
    remaining_question_type_quotas,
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

    def test_question_text_must_be_meaningful_and_bounded(self):
        self.assertTrue(is_clear_question_text("حاصل ۲ + ۲ چند است؟"))
        self.assertFalse(is_clear_question_text(""))
        self.assertFalse(is_clear_question_text("؟؟؟"))
        self.assertFalse(is_clear_question_text("الف"))
        self.assertFalse(is_clear_question_text("س" * 1001))
        self.assertFalse(is_clear_question_text(None))

    def test_multiple_choice_options_must_be_distinct_and_nonempty(self):
        self.assertTrue(has_distinct_options(["الف", "ب", "ج", "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", "ب ", "د"]))
        self.assertFalse(has_distinct_options(["الف", "", "ج", "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", "ج"]))
        self.assertFalse(has_distinct_options(["الف", "ب", None, "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", {}, "د"]))
        self.assertFalse(has_distinct_options(["الف", "ب", True, "د"]))

    def test_mixed_question_quotas_are_balanced(self):
        self.assertEqual(question_type_quotas(8), {
            "mcq": 2, "tf": 2, "blank": 2, "short": 2
        })
        self.assertEqual(question_type_quotas(6), {
            "mcq": 2, "tf": 2, "blank": 1, "short": 1
        })
        self.assertEqual(sum(question_type_quotas(7).values()), 7)

    def test_mixed_question_quotas_reject_invalid_totals(self):
        for value in (0, -1, True, "4", 2.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    question_type_quotas(value)

    def test_remaining_question_quotas_never_go_below_zero(self):
        targets = question_type_quotas(5)
        remaining = remaining_question_type_quotas(
            targets, {"mcq": 2, "tf": 1, "blank": 0, "short": 0}
        )
        self.assertEqual(remaining, {
            "mcq": 0, "tf": 0, "blank": 1, "short": 1
        })

    def test_requested_count_accepts_integers_and_persian_digits(self):
        self.assertEqual(parse_requested_count(5, 50), 5)
        self.assertEqual(parse_requested_count("۱۲", 50), 12)
        self.assertEqual(parse_requested_count(" 7 ", 30, "تمرین"), 7)

    def test_requested_count_rejects_invalid_or_fractional_values(self):
        for value in (True, False, 2.5, "2.5", "abc", "", None, 0, -1, 51):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_requested_count(value, 50)

    def test_true_false_answer_must_be_integer_zero_or_one(self):
        self.assertTrue(is_true_false_answer(0))
        self.assertTrue(is_true_false_answer(1))
        for value in (True, False, "0", "1", 0.0, 2, None):
            with self.subTest(value=value):
                self.assertFalse(is_true_false_answer(value))


if __name__ == "__main__":
    unittest.main()
