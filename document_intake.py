"""Safe text extraction for teacher-provided PDF and DOCX files."""

from __future__ import annotations

import io
import re
import time
from pathlib import Path

import fitz
from docx import Document

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_OCR_PAGES = 12
MAX_TEXT_CHARS = 50_000
MAX_IMAGE_PIXELS = 20_000_000
OCR_PAGE_TIMEOUT_SECONDS = 15
UPLOAD_SESSION_TTL_SECONDS = 20 * 60


def validate_upload_size(actual_size: int, reported_size: int | None = None) -> None:
    if reported_size is not None and reported_size > MAX_FILE_BYTES:
        raise DocumentIntakeError('حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.')
    if not isinstance(actual_size, int) or actual_size < 0 or actual_size > MAX_FILE_BYTES:
        raise DocumentIntakeError('حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.')


def is_upload_session_expired(uploaded_at: float, now: float | None = None) -> bool:
    try:
        timestamp = float(uploaded_at)
        current = time.time() if now is None else float(now)
    except (TypeError, ValueError):
        return True
    return timestamp <= 0 or current < timestamp or current - timestamp > UPLOAD_SESSION_TTL_SECONDS


class DocumentIntakeError(ValueError):
    pass


def _clean_text(value: str) -> str:
    value = (value or '').replace('\x00', '')
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = re.sub(r'[ \t]+', ' ', value)
    value = re.sub(r'\n{3,}', '\n\n', value)
    return value.strip()


def _ocr_pdf_page(page) -> str:
    """OCR one image-based PDF page with the local Persian/English Tesseract models."""
    try:
        import pytesseract
        from PIL import Image

        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(2, 2),
            colorspace=fitz.csGRAY,
            alpha=False,
        )
        image = Image.open(io.BytesIO(pixmap.tobytes('png')))
        return pytesseract.image_to_string(
            image,
            lang='fas+eng',
            config='--psm 6',
            timeout=OCR_PAGE_TIMEOUT_SECONDS,
        )
    except ImportError as exc:
        raise DocumentIntakeError(
            'امکان OCR روی این سرور نصب نیست؛ لطفاً نسخه متنی PDF را ارسال کنید.'
        ) from exc
    except Exception as exc:
        message = str(exc).lower()
        if 'tesseract' in message or 'language' in message or 'fas' in message:
            raise DocumentIntakeError(
                'موتور OCR فارسی در دسترس نیست؛ لطفاً کمی بعد یا با نسخه متنی فایل تلاش کنید.'
            ) from exc
        raise DocumentIntakeError(
            'خواندن یکی از صفحات تصویری با OCR ناموفق بود؛ کیفیت تصویر را بررسی کنید.'
        ) from exc


def _ocr_image(image) -> str:
    """OCR one validated image using local Persian/English Tesseract models."""
    try:
        import pytesseract
        from PIL import ImageOps

        prepared = ImageOps.exif_transpose(image).convert('L')
        return pytesseract.image_to_string(
            prepared,
            lang='fas+eng',
            config='--psm 6',
            timeout=OCR_PAGE_TIMEOUT_SECONDS,
        )
    except ImportError as exc:
        raise DocumentIntakeError(
            'امکان OCR روی این سرور نصب نیست؛ لطفاً فایل دیگری ارسال کنید.'
        ) from exc
    except Exception as exc:
        message = str(exc).lower()
        if 'tesseract' in message or 'language' in message or 'fas' in message:
            raise DocumentIntakeError(
                'موتور OCR فارسی در دسترس نیست؛ لطفاً کمی بعد دوباره تلاش کنید.'
            ) from exc
        raise DocumentIntakeError(
            'خواندن تصویر با OCR ناموفق بود؛ وضوح و جهت تصویر را بررسی کنید.'
        ) from exc


def _open_validated_image(content: bytes):
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(content)) as probe:
            if getattr(probe, 'n_frames', 1) != 1:
                raise DocumentIntakeError('تصویر متحرک پشتیبانی نمی‌شود؛ یک تصویر ثابت ارسال کنید.')
            probe.verify()
        image = Image.open(io.BytesIO(content))
        image.load()
        image = ImageOps.exif_transpose(image)
        if image.width < 1 or image.height < 1:
            raise DocumentIntakeError('ابعاد تصویر معتبر نیست.')
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise DocumentIntakeError('ابعاد تصویر بیش از حد بزرگ است؛ تصویر را کوچک‌تر کنید.')
        return image
    except DocumentIntakeError:
        raise
    except Exception as exc:
        raise DocumentIntakeError('فایل تصویر معتبر یا قابل‌خواندن نیست.') from exc


def extract_document_text(filename: str, content: bytes) -> dict:
    if not isinstance(filename, str) or not filename.strip():
        raise DocumentIntakeError('نام فایل معتبر نیست.')
    if not isinstance(content, (bytes, bytearray)) or not content:
        raise DocumentIntakeError('فایل خالی یا نامعتبر است.')
    validate_upload_size(len(content))

    suffix = Path(filename).suffix.lower()
    ocr_pages = 0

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

                chunks = []
                image_pages = []
                for page_number, page in enumerate(document):
                    page_text = page.get_text('text')
                    chunks.append(page_text)
                    if len(_clean_text(page_text)) < 40 and page.get_images(full=True):
                        image_pages.append(page_number)

                if len(image_pages) > MAX_OCR_PAGES:
                    raise DocumentIntakeError(
                        f'این PDF بیش از {MAX_OCR_PAGES} صفحه تصویری دارد. '
                        'برای جلوگیری از پردازش ناقص، فایل را به چند بخش کوچک‌تر تقسیم کنید.'
                    )

                for page_number in image_pages:
                    ocr_text = _ocr_pdf_page(document.load_page(page_number))
                    chunks[page_number] = _clean_text(chunks[page_number] + '\n' + ocr_text)
                    ocr_pages += 1

        except DocumentIntakeError:
            raise
        except Exception as exc:
            raise DocumentIntakeError('فایل PDF سالم و قابل‌خواندن نیست.') from exc

        text = _clean_text('\n\n'.join(chunks))
        fmt = 'pdf'

    elif suffix in ('.png', '.jpg', '.jpeg', '.webp'):
        image = _open_validated_image(bytes(content))
        text = _clean_text(_ocr_image(image))
        page_count = 1
        ocr_pages = 1
        fmt = 'image'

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
        raise DocumentIntakeError('فعلاً فایل PDF، Word با پسوند DOCX و تصویر PNG/JPG/WEBP پشتیبانی می‌شود.')

    if not text:
        raise DocumentIntakeError(
            'متن قابل‌خواندنی در فایل پیدا نشد. وضوح تصویر یا کیفیت اسکن را بررسی کنید.'
        )
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS].rstrip()

    return {
        'text': text,
        'format': fmt,
        'pages': page_count,
        'ocr_pages': ocr_pages,
    }
