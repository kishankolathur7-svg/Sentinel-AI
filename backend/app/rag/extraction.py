"""Utilities for extracting text from uploaded documents."""

import csv
import io
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


def extract_txt(content: bytes) -> str:
    """Extract text from a UTF-8 text file."""

    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("TXT file must use UTF-8 encoding") from exc


def extract_csv(content: bytes) -> str:
    """Extract readable text from a CSV file."""

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV file must use UTF-8 encoding") from exc

    rows = csv.reader(io.StringIO(decoded))

    return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)


def extract_pdf(content: bytes) -> str:
    """Extract readable text from a PDF file."""

    try:
        reader = PdfReader(BytesIO(content))

        if reader.is_encrypted:
            raise ValueError("Encrypted PDF files are not supported")

        pages = [page.extract_text() or "" for page in reader.pages]

        return "\n".join(text for text in pages if text.strip())

    except PdfReadError as exc:
        raise ValueError("Could not read the PDF file") from exc
