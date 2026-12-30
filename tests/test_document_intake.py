import unittest
from io import BytesIO
import fitz
from docx import Document
from document_intake import DocumentIntakeError, MAX_FILE_BYTES, extract_document_text

def make_pdf(text='سلام، این متن آزمون است.'):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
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
    def test_extracts_pdf_text(self):
        result = extract_document_text('exam.pdf', make_pdf())
        self.assertEqual(result['format'], 'pdf')
        self.assertEqual(result['pages'], 1)
        self.assertIn('متن آزمون', result['text'])

    def test_extracts_docx_paragraphs_and_tables(self):
        result = extract_document_text('lesson.docx', make_docx())
        self.assertEqual(result['format'], 'docx')
        self.assertIn('متن فارسی سند', result['text'])
        self.assertIn('سوال | پاسخ', result['text'])

    def test_rejects_empty_and_unsupported_files(self):
        for name, payload in (('x.pdf', b''), ('x.txt', b'hello')):
            with self.subTest(name=name), self.assertRaises(DocumentIntakeError):
                extract_document_text(name, payload)

    def test_rejects_oversized_file_before_parsing(self):
        with self.assertRaises(DocumentIntakeError):
            extract_document_text('x.pdf', b'x' * (MAX_FILE_BYTES + 1))

    def test_rejects_corrupt_documents(self):
        for name in ('broken.pdf', 'broken.docx'):
            with self.subTest(name=name), self.assertRaises(DocumentIntakeError):
                extract_document_text(name, b'not a document')

    def test_rejects_pdf_without_extractable_text(self):
        doc = fitz.open()
        doc.new_page()
        data = doc.tobytes()
        doc.close()
        with self.assertRaises(DocumentIntakeError):
            extract_document_text('blank.pdf', data)

if __name__ == '__main__':
    unittest.main()
