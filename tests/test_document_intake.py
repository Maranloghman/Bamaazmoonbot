import unittest
from io import BytesIO
from unittest.mock import patch

import fitz
from docx import Document
from PIL import Image

from document_intake import (
    DocumentIntakeError,
    MAX_FILE_BYTES,
    MAX_IMAGE_PIXELS,
    MAX_OCR_PAGES,
    extract_document_text,
    is_upload_session_expired,
    validate_upload_size,
)


def make_pdf(text='Sample exam text'):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 100), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf(pages=1):
    image_data = BytesIO()
    Image.new('RGB', (500, 300), 'white').save(image_data, format='PNG')
    image_bytes = image_data.getvalue()
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_image(page.rect, stream=image_bytes)
    data = doc.tobytes()
    doc.close()
    return data


def make_docx():
    doc = Document()
    doc.add_paragraph('متن فارسی سند')
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'سوال'
    table.cell(0, 1).text = 'پاسخ'
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


class DocumentIntakeTests(unittest.TestCase):
    def test_extracts_pdf_text_without_running_ocr(self):
        with patch('document_intake._ocr_pdf_page') as ocr:
            result = extract_document_text('exam.pdf', make_pdf())
        self.assertEqual(result['format'], 'pdf')
        self.assertEqual(result['pages'], 1)
        self.assertEqual(result['ocr_pages'], 0)
        self.assertIn('Sample exam text', result['text'])
        ocr.assert_not_called()

    def test_ocr_extracts_scanned_pdf_page(self):
        with patch('document_intake._ocr_pdf_page', return_value='متن خوانده‌شده فارسی') as ocr:
            result = extract_document_text('scan.pdf', make_scanned_pdf())
        self.assertEqual(result['ocr_pages'], 1)
        self.assertIn('متن خوانده‌شده فارسی', result['text'])
        ocr.assert_called_once()

    def test_rejects_scanned_pdf_over_ocr_page_limit(self):
        payload = make_scanned_pdf(MAX_OCR_PAGES + 1)
        with patch('document_intake._ocr_pdf_page') as ocr:
            with self.assertRaisesRegex(DocumentIntakeError, 'تقسیم کنید'):
                extract_document_text('large_scan.pdf', payload)
        ocr.assert_not_called()

    def test_ocr_extracts_uploaded_image(self):
        image_data = BytesIO()
        Image.new('RGB', (600, 400), 'white').save(image_data, format='PNG')
        with patch('document_intake._ocr_image', return_value='متن تصویر فارسی') as ocr:
            result = extract_document_text('lesson.png', image_data.getvalue())
        self.assertEqual(result['format'], 'image')
        self.assertEqual(result['pages'], 1)
        self.assertEqual(result['ocr_pages'], 1)
        self.assertEqual(result['text'], 'متن تصویر فارسی')
        ocr.assert_called_once()

    def test_rejects_invalid_image_bytes(self):
        with self.assertRaisesRegex(DocumentIntakeError, 'تصویر معتبر'):
            extract_document_text('broken.png', b'not an image')

    def test_rejects_oversized_image_dimensions(self):
        image_data = BytesIO()
        Image.new('RGB', (5000, 5000), 'white').save(image_data, format='PNG')
        with self.assertRaisesRegex(DocumentIntakeError, 'ابعاد تصویر'):
            extract_document_text('huge.png', image_data.getvalue())

    def test_extracts_docx_paragraphs_and_tables(self):
        result = extract_document_text('lesson.docx', make_docx())
        self.assertEqual(result['format'], 'docx')
        self.assertIn('متن فارسی سند', result['text'])
        self.assertIn('سوال | پاسخ', result['text'])
        self.assertEqual(result['ocr_pages'], 0)

    def test_rejects_empty_and_unsupported_files(self):
        for name, payload in (('x.pdf', b''), ('x.txt', b'hello')):
            with self.subTest(name=name), self.assertRaises(DocumentIntakeError):
                extract_document_text(name, payload)

    def test_rejects_oversized_file_before_parsing(self):
        with self.assertRaises(DocumentIntakeError):
            extract_document_text('x.pdf', b'x' * (MAX_FILE_BYTES + 1))

    def test_upload_size_checks_reported_and_actual_bytes(self):
        validate_upload_size(100, 100)
        with self.assertRaises(DocumentIntakeError):
            validate_upload_size(100, MAX_FILE_BYTES + 1)
        with self.assertRaises(DocumentIntakeError):
            validate_upload_size(MAX_FILE_BYTES + 1, 100)

    def test_upload_session_expiry_and_invalid_timestamps(self):
        self.assertFalse(is_upload_session_expired(1000, now=1001))
        self.assertTrue(is_upload_session_expired(1000, now=2201))
        self.assertTrue(is_upload_session_expired(None, now=1001))
        self.assertTrue(is_upload_session_expired(1100, now=1000))

    def test_rejects_corrupt_documents(self):
        for name in ('broken.pdf', 'broken.docx'):
            with self.subTest(name=name), self.assertRaises(DocumentIntakeError):
                extract_document_text(name, b'not a document')

    def test_rejects_blank_pdf_without_images_or_text(self):
        doc = fitz.open()
        doc.new_page()
        data = doc.tobytes()
        doc.close()
        with self.assertRaises(DocumentIntakeError):
            extract_document_text('blank.pdf', data)


if __name__ == '__main__':
    unittest.main()
