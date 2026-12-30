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

    decoded = None

    for encoding in ("utf-8-sig", "cp1252"):
        try:
            decoded = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise ValueError("CSV file encoding is not supported")

    try:
        rows = list(csv.reader(io.StringIO(decoded)))

        if not rows:
            return ""

        headers = [cell.strip() for cell in rows[0]]
        formatted_rows = [" | ".join(headers)]

        for row in rows[1:]:
            values = [cell.strip() for cell in row]
            formatted_rows.append(" | ".join(values))

        return "\n".join(formatted_rows)

    except csv.Error as exc:
        raise ValueError("Could not parse the CSV file") from exc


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
