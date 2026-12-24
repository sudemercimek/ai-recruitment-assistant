"""Read text from an uploaded CV (PDF or TXT)."""
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.config import MAX_CV_BYTES


def read_cv(filename: str, content: bytes) -> str:
    """Return the text of the CV or raise ValueError with a clear message."""
    extension = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if extension not in ("pdf", "txt"):
        raise ValueError("Only PDF and TXT files are supported.")
    if not content:
        raise ValueError("The file is empty.")
    if len(content) > MAX_CV_BYTES:
        raise ValueError("The file is larger than 10 MB.")

    if extension == "txt":
        if content.startswith(b"%PDF-") or b"\x00" in content:
            raise ValueError("The file content does not match a TXT file.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("The TXT file is not valid UTF-8 text.") from None
    else:
        if not content.startswith(b"%PDF-"):
            raise ValueError("This is not a valid PDF file.")
        try:
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted:
                raise ValueError("Encrypted PDF files are not supported.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except PyPdfError:
            raise ValueError("The PDF could not be read.") from None

    if not text.strip():
        raise ValueError(
            "No readable text found. Scanned PDFs need OCR, which is not supported."
        )
    return text
