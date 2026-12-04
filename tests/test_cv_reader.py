from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.cv_reader import read_cv


def test_reads_txt():
    assert "Python" in read_cv("cv.txt", "Skills: Python".encode("utf-8"))


def test_rejects_unknown_extension():
    with pytest.raises(ValueError, match="PDF and TXT"):
        read_cv("cv.docx", b"data")


def test_rejects_empty_file():
    with pytest.raises(ValueError, match="empty"):
        read_cv("cv.txt", b"")


def test_rejects_fake_pdf():
    with pytest.raises(ValueError, match="not a valid PDF"):
        read_cv("cv.pdf", b"hello")


def test_rejects_pdf_without_text():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(ValueError, match="No readable text"):
        read_cv("scan.pdf", buffer.getvalue())
