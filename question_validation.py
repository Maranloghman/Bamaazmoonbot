"""Shared validation helpers for generated assessment questions."""
import re

SUPPORTED_QUESTION_TYPES = frozenset({"mcq", "tf", "blank", "short"})


def is_supported_question_type(value):
    """Return whether a generated question declares a supported type."""
    return isinstance(value, str) and value.strip().lower() in SUPPORTED_QUESTION_TYPES


def is_answer_index(value, option_count):
    """Accept an actual integer index, but never bool (a Python int subclass)."""
    return type(value) is int and 0 <= value < option_count


def is_clear_question_text(value, minimum=5, maximum=1000):
    """Reject empty, punctuation-only, or implausibly long generated question text."""
    if not isinstance(value, str):
        return False
    normalized = re.sub(r"\s+", "", value)
    if not minimum <= len(normalized) <= maximum:
        return False
    return any(character.isalnum() or "\u0600" <= character <= "\u06ff"
               for character in normalized)


def has_distinct_options(options, expected_count=4):
    """Require the expected number of non-empty, textually distinct options."""
    if not isinstance(options, list) or len(options) != expected_count:
        return False
    normalized = []
    for option in options:
        if isinstance(option, bool) or option is None or isinstance(option, (list, dict)):
            return False
        if not isinstance(option, (str, int, float)):
            return False
        key = re.sub(r"\s+", "", str(option)).casefold()
        if not key:
            return False
        normalized.append(key)
    return len(set(normalized)) == expected_count


def is_true_false_answer(value):
    """Accept only integer 0 or 1, not booleans or lookalike values."""
    return type(value) is int and value in (0, 1)



def question_type_quotas(total):
    """Split a requested mixed set as evenly as possible across supported types."""
    if type(total) is not int or total < 1:
        raise ValueError("total must be a positive integer")
    types = ("mcq", "tf", "blank", "short")
    base, extra = divmod(total, len(types))
    return {kind: base + (1 if index < extra else 0)
            for index, kind in enumerate(types)}


def remaining_question_type_quotas(targets, accepted):
    """Return positive per-type deficits after already accepted questions."""
    return {
        kind: max(0, targets[kind] - accepted.get(kind, 0))
        for kind in targets
    }


def parse_requested_count(value, maximum, label="سوال"):
    """Parse a positive whole-number request without silently truncating floats or bools."""
    if type(value) is int:
        requested = value
    elif isinstance(value, str):
        normalized = value.translate(str.maketrans(
            "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
        )).strip()
        if not re.fullmatch(r"\d+", normalized):
            raise ValueError(f"تعداد {label} درخواستی معتبر نیست.")
        requested = int(normalized)
    else:
        raise ValueError(f"تعداد {label} درخواستی معتبر نیست.")
    if requested < 1 or requested > maximum:
        raise ValueError(f"تعداد {label} باید بین ۱ تا {maximum} باشد.")
    return requested
