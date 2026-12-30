"""Safe text extraction for teacher-provided PDF and DOCX files."""

from __future__ import annotations

import io
import re
from pathlib import Path

import fitz
from docx import Document

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_TEXT_CHARS = 50_000

class DocumentIntakeError(ValueError):
    pass

def _clean_text(value: str) -> str:
    value = (value or '').replace('\x00', '')
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = re.sub(r'[ \t]+', ' ', value)
    value = re.sub(r'\n{3,}', '\n\n', value)
    return value.strip()

def extract_document_text(filename: str, content: bytes) -> dict:
    if not isinstance(filename, str) or not filename.strip():
        raise DocumentIntakeError('نام فایل معتبر نیست.')
    if not isinstance(content, (bytes, bytearray)) or not content:
        raise DocumentIntakeError('فایل خالی یا نامعتبر است.')
    if len(content) > MAX_FILE_BYTES:
        raise DocumentIntakeError('حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.')
    suffix = Path(filename).suffix.lower()
    if suffix == '.pdf':
        try:
            with fitz.open(stream=bytes(content), filetype='pdf') as document:
                if document.is_encrypted:
                    raise DocumentIntakeError('فایل PDF رمزگذاری شده است؛ نسخه بدون رمز را ارسال کنید.')
                page_count = document.page_count
                if page_count < 1:
                    raise DocumentIntakeError('فایل PDF صفحه‌ای ندارد.')
                if page_count > MAX_PDF_PAGES:
                    raise DocumentIntakeError('PDF نباید بیشتر از ۵۰ صفحه داشته باشد.')
                chunks = [page.get_text('text') for page in document]
        except DocumentIntakeError:
            raise
        except Exception as exc:
            raise DocumentIntakeError('فایل PDF سالم و قابل‌خواندن نیست.') from exc
        text = _clean_text('\n\n'.join(chunks))
        fmt = 'pdf'
    elif suffix == '.docx':
        try:
            document = Document(io.BytesIO(bytes(content)))
            chunks = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    chunks.append(' | '.join(cell.text for cell in row.cells))
        except Exception as exc:
            raise DocumentIntakeError('فایل Word معتبر یا قابل‌خواندن نیست.') from exc
        text = _clean_text('\n'.join(chunks))
        page_count = 1
        fmt = 'docx'
    else:
        raise DocumentIntakeError('فعلاً فقط فایل PDF و Word با پسوند DOCX پشتیبانی می‌شود.')
    if not text:
        raise DocumentIntakeError('متن قابل‌استخراجی در فایل پیدا نشد. اگر PDF اسکن‌شده یا تصویری است، فعلاً باید OCR به آن اضافه شود.')
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS].rstrip()
    return {'text': text, 'format': fmt, 'pages': page_count}
