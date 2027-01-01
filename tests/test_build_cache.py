import json
import unittest
from unittest.mock import patch

import build_cache


class FakePage:
    def __init__(self, text):
        self.text = text
        self.sort_requested = None

    def get_text(self, mode, sort=False):
        self.sort_requested = sort
        return self.text


class FakeDocument:
    def __init__(self, pages):
        self.pages = [FakePage(page) for page in pages]

    def __iter__(self):
        return iter(self.pages)

    def get_toc(self, simple=True):
        return []

    def close(self):
        pass


class BuildCacheTests(unittest.TestCase):
    def test_specific_lesson_title_wins_over_generic_lesson_number(self):
        pages = [
            "در درس ۹ درباره خواندن و نوشتن گفت‌وگو می‌کنیم.",
            "درس ۹: بوی نرگس\nبوی نرگس را در این متن می‌خوانیم.",
        ]
        item = {"title": "درس ۹: بوی نرگس", "search": "درس ۹"}
        self.assertEqual(build_cache.find_page_for_title(pages, item), 1)

    def test_long_contents_page_is_detected_and_skipped(self):
        contents = "فهرست\n" + ("فصل ۱ عدد و الگوها ۱۲\nفصل ۲ کسر ۳۴\n" * 90)
        pages = [contents, "فصل ۱: عدد و الگوها\nمتن واقعی فصل اول."]
        self.assertTrue(build_cache.is_toc_page(contents))
        self.assertEqual(
            build_cache.find_page_for_title(
                pages, {"title": "فصل ۱: عدد و الگوها", "search": "فصل ۱"}
            ),
            1,
        )

    def test_partial_title_fragment_does_not_match_body_text(self):
        pages = [
            "در این بخش نسبت و تناسب را مرور می‌کنیم، اما عنوان فصل نیست.",
            "فصل سوم: نسبت، تناسب و درصد\nمتن واقعی فصل.",
        ]
        item = {"title": "فصل ۳: نسبت، تناسب و درصد", "search": "فصل ۳"}
        self.assertEqual(build_cache.find_page_for_title(pages, item), 1)

    def test_shared_empty_title_page_uses_later_lesson_body_page(self):
        pages = [
            "متن پایان درس هشتم و تمرین‌ها.",
            "درس نهم: بوی نرگس\nدرس هشتم: پیراهن بهشتی",
            "متن درس هشتم که در صفحه بعد از صفحه عنوان ادامه دارد.",
            "تمرین‌های پایانی درس هشتم.",
            "درس نهم\nمتن اصلی درس نهم درباره بوی گل نرگس و شعر آن.",
        ]
        item = {"title": "درس ۹: بوی نرگس", "search": "درس ۹"}
        self.assertEqual(build_cache.find_page_for_title(pages, item), 4)

    def test_missing_titles_are_not_assigned_guessed_page_numbers(self):
        pages = [
            "درس اول: آب\nمتن واقعی درس اول درباره آب است.",
            "یک صفحه میانی بدون عنوان درس.",
            "پایان کتاب و واژه‌نامه.",
        ]
        titles = [
            {"title": "درس اول: آب", "search": "درس اول"},
            {"title": "درس دوم: ابر", "search": "درس دوم"},
            {"title": "درس سوم: مدرسه", "search": "درس سوم"},
        ]
        result = build_cache.find_chapters_by_titles(pages, titles)
        self.assertEqual(result, [{"page": 0, "title": "درس اول: آب"}])

    def test_outline_and_regex_supplement_incomplete_title_mapping(self):
        primary = [
            {"page": 0, "title": "درس ۱: آب"},
            {"page": 4, "title": "درس ۳: مدرسه"},
        ]
        outline = [
            {"page": 0, "title": "درس ۱: آب"},
            {"page": 2, "title": "درس ۲: ابر"},
            {"page": 4, "title": "درس ۳: مدرسه"},
        ]
        regex = [
            {"page": 2, "title": "درس ۲"},
            {"page": 6, "title": "درس ۴: خانه"},
        ]
        merged = build_cache.merge_chapter_candidates(primary, outline)
        merged = build_cache.merge_chapter_candidates(merged, regex)
        self.assertEqual(
            merged,
            [
                {"page": 0, "title": "درس ۱: آب"},
                {"page": 2, "title": "درس ۲: ابر"},
                {"page": 4, "title": "درس ۳: مدرسه"},
                {"page": 6, "title": "درس ۴: خانه"},
            ],
        )

    def test_persian_title_mappings_do_not_contain_social_studies_chapter_names(self):
        with open("data/titles.json", encoding="utf-8") as source:
            titles = json.load(source)
        for key in ("2:farsi", "3:farsi"):
            names = [item["title"] for item in titles[key]]
            self.assertFalse(any(name.startswith("فصل ") for name in names), key)
        self.assertIn("درس ۹: بوی نرگس", [item["title"] for item in titles["3:farsi"]])

    def test_supplemental_candidates_are_filtered_by_subject_structure(self):
        candidates = [
            {"page": 1, "title": "درس اول: عددنویسی"},
            {"page": 3, "title": "فصل اول: عددنویسی و الگوها"},
            {"page": 5, "title": "فصل دوم: کسر"},
        ]
        filtered = build_cache.filter_chapter_candidates_by_prefix(
            candidates, build_cache.SUBJECT_CHAPTER_PREFIXES["math"]
        )
        self.assertEqual(
            filtered,
            [
                {"page": 3, "title": "فصل اول: عددنویسی و الگوها"},
                {"page": 5, "title": "فصل دوم: کسر"},
            ],
        )

    def test_science_supplemental_candidates_keep_lessons_and_chapters(self):
        candidates = [
            {"page": 1, "title": "درس اول: زنگ علوم"},
            {"page": 3, "title": "فصل اول: علوم زندگی"},
            {"page": 5, "title": "نگاره اول: سلام"},
        ]
        filtered = build_cache.filter_chapter_candidates_by_prefix(
            candidates, build_cache.SUBJECT_CHAPTER_PREFIXES["science"]
        )
        self.assertEqual(
            filtered,
            [
                {"page": 1, "title": "درس اول: زنگ علوم"},
                {"page": 3, "title": "فصل اول: علوم زندگی"},
            ],
        )

    def test_persian_supplemental_candidates_keep_lessons_not_chapters(self):
        candidates = [
            {"page": 1, "title": "فصل اول: آفرینش"},
            {"page": 3, "title": "درس اول: آفریدگار زیبایی"},
            {"page": 5, "title": "نگاره اول: سلام"},
        ]
        filtered = build_cache.filter_chapter_candidates_by_prefix(
            candidates, build_cache.SUBJECT_CHAPTER_PREFIXES["farsi"]
        )
        self.assertEqual(
            filtered,
            [
                {"page": 3, "title": "درس اول: آفریدگار زیبایی"},
                {"page": 5, "title": "نگاره اول: سلام"},
            ],
        )


    def test_number_match_finds_heading_embedded_in_footer_line(self):
        pages = [
            "متن صفحه قبلی.",
            "متن پایانی\nی بزرگ درس یازدهم: نویسنده",
            "متن درس دوازدهم.",
        ]
        self.assertEqual(
            build_cache.find_page_by_number(pages, "درس", "11", 0),
            1,
        )

    def test_structural_heading_is_detected_in_middle_of_page(self):
        lines = [f"متن توضیحی صفحه شماره {i}." for i in range(1, 16)]
        lines.insert(9, "فصل دوم: کسر")
        headings = build_cache.extract_structural_headings("\n".join(lines))
        self.assertIn(("فصل", "دوم", "کسر"), headings)

    def test_regex_extracts_multiple_headings_from_one_merged_line(self):
        pages = [
            "متن عادی.",
            "ی بزرگ درس یازدهم: نویسنده درس دوازدهم: ایران عزیز",
        ]
        extracted = build_cache.extract_chapters_by_regex(pages)
        self.assertEqual(
            extracted,
            [
                {"page": 1, "title": "درس یازدهم: نویسنده"},
                {"page": 1, "title": "درس دوازدهم: ایران عزیز"},
            ],
        )

    def test_merge_deduplicates_digit_and_word_ordinals(self):
        merged = build_cache.merge_chapter_candidates(
            [{"page": 4, "title": "درس ۱۱: نویسنده"}],
            [{"page": 5, "title": "درس یازدهم: نویسنده"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "درس ۱۱: نویسنده")


    def test_extracts_lesson_numbers_through_twentieth(self):
        for word, number in [
            ("سیزدهم", "13"),
            ("چهاردهم", "14"),
            ("پانزدهم", "15"),
            ("نوزدهم", "19"),
            ("بیستم", "20"),
        ]:
            self.assertEqual(
                build_cache.extract_chapter_info(f"درس {word}: عنوان درس"),
                ("درس", word),
            )
            pages = [build_cache.norm_fa(f"متن آغازین\nدرس {word}: عنوان درس")]
            self.assertEqual(
                build_cache.find_page_by_number(pages, "درس", number, 0),
                0,
            )

    def test_title_search_terms_strip_persian_ordinal_prefix(self):
        terms = build_cache.title_search_terms("درس سیزدهم: علی و معصومه")
        self.assertIn("علیومعصومه", terms)
        self.assertNotIn("درس سیزدهم: علی و معصومه", terms)

    def test_persian_ordinal_and_numeric_title_boundaries_deduplicate(self):
        merged = build_cache.merge_chapter_candidates(
            [{"page": 2, "title": "درس ۱۳: علی و معصومه"}],
            [{"page": 3, "title": "درس سیزدهم: علی و معصومه"}],
        )
        self.assertEqual(len(merged), 1)

    def test_unreliable_book_has_no_fabricated_equal_section_chapters(self):
        pages = [
            "این صفحه فقط متن عادی دارد و عنوان درس مشخصی در آن نیست.",
            "این هم یک صفحه دیگر بدون عنوان فصل یا درس است.",
            "متن پایانی کتاب بدون نشانه مرزبندی فصل‌ها.",
        ]
        with patch.object(build_cache.fitz, "open", return_value=FakeDocument(pages)):
            data = build_cache.extract_book_data("fake.pdf")
        self.assertEqual(data["chapters"], [])
        self.assertEqual(len(data["pages"]), 3)


    def test_regex_extraction_never_uses_contents_page_as_a_chapter_boundary(self):
        contents = "فهرست\\nفصل ۱: عدد و الگوها ۱۲\\nفصل ۲: کسر ۳۴\\nفصل ۳: هندسه ۵۶"
        pages = [contents, "فصل ۱: عدد و الگوها\\nمتن واقعی فصل اول.", "فصل ۲: کسر\\nمتن واقعی فصل دوم."]
        result = build_cache.extract_chapters_by_regex(pages)
        self.assertEqual([item["page"] for item in result], [1, 2])

    def test_page_text_extraction_preserves_native_rtl_reading_order(self):
        page = FakePage("فصل اول\\nمتن فصل")
        self.assertEqual(build_cache.extract_page_text(page), "فصل اول\\nمتن فصل")
        # Geometric sorting can scramble Persian right-to-left text.
        self.assertIsNone(page.sort_requested)


if __name__ == "__main__":
    unittest.main()
