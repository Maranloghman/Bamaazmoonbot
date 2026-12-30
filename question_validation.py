"""Shared validation helpers for generated assessment questions."""
import re

SUPPORTED_QUESTION_TYPES = frozenset({"mcq", "tf", "blank", "short"})


def is_supported_question_type(value):
    """Return whether a generated question declares a supported type."""
    return isinstance(value, str) and value.strip().lower() in SUPPORTED_QUESTION_TYPES


def is_answer_index(value, option_count):
    """Accept an actual integer index, but never bool (a Python int subclass)."""
    return type(value) is int and 0 <= value < option_count


def has_distinct_options(options, expected_count=4):
    """Require the expected number of non-empty, textually distinct options."""
    if not isinstance(options, list) or len(options) != expected_count:
        return False
    normalized = []
    for option in options:
        if not isinstance(option, str):
            option = str(option)
        key = re.sub(r"\\s+", "", option).casefold()
        if not key:
            return False
        normalized.append(key)
    return len(set(normalized)) == expected_count


def is_true_false_answer(value):
    """Accept only integer 0 or 1, not booleans or lookalike values."""
    return type(value) is int and value in (0, 1)
