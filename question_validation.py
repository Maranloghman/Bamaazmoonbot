"""Shared validation helpers for generated assessment questions."""

SUPPORTED_QUESTION_TYPES = frozenset({"mcq", "tf", "blank", "short"})


def is_supported_question_type(value):
    """Return whether a generated question declares a supported type."""
    return isinstance(value, str) and value.strip().lower() in SUPPORTED_QUESTION_TYPES
