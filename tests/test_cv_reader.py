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


def test_rejects_empty_pdf():
    with pytest.raises(ValueError, match="empty"):
        read_cv("cv.pdf", b"")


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


def test_rejects_txt_extension_with_pdf_content():
    with pytest.raises(ValueError, match="does not match"):
        read_cv("cv.txt", b"%PDF-1.7")


def test_rejects_invalid_utf8_txt():
    with pytest.raises(ValueError, match="UTF-8"):
        read_cv("cv.txt", b"\xff\xfdtext")


def test_rejects_oversized_file(monkeypatch):
    import app.cv_reader as cv_reader

    monkeypatch.setattr(cv_reader, "MAX_CV_BYTES", 4)
    with pytest.raises(ValueError, match="larger than"):
        read_cv("cv.txt", b"12345")


def test_rejects_encrypted_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("test-password")
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(ValueError, match="Encrypted"):
        read_cv("cv.pdf", buffer.getvalue())


def test_malformed_pdf_error_does_not_include_pdf_contents():
    with pytest.raises(ValueError, match="PDF could not be read") as error:
        read_cv("cv.pdf", b"%PDF-1.7\nprivate candidate text")
    assert "private candidate text" not in str(error.value)
