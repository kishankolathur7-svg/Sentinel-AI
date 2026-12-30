"""Tests for TXT, CSV and PDF document extraction."""

from io import BytesIO

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from app.rag.extraction import extract_csv, extract_pdf, extract_txt


def test_extract_txt():
    content = b"Hello Sentinel AI"

    assert extract_txt(content) == "Hello Sentinel AI"


def test_extract_txt_with_utf8_bom():
    content = b"\xef\xbb\xbfHello"

    assert extract_txt(content) == "Hello"


def test_extract_csv():
    content = b"name,role\nAlice,Engineer\nBob,Designer"

    assert extract_csv(content) == ("name | role\nAlice | Engineer\nBob | Designer")


def test_extract_txt_rejects_invalid_encoding():
    with pytest.raises(ValueError):
        extract_txt(b"\xff\xfe")


def test_extract_csv_rejects_invalid_encoding():
    with pytest.raises(ValueError):
        extract_csv(b"\x81")


def test_extract_csv_supports_windows_encoding():
    content = "name,city\nAndré,Montréal".encode("cp1252")

    result = extract_csv(content)

    assert "André" in result
    assert "Montréal" in result


def test_extract_pdf_with_blank_page():
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)

    buffer = BytesIO()
    writer.write(buffer)

    assert extract_pdf(buffer.getvalue()) == ""


def test_extract_pdf_rejects_invalid_file():
    with pytest.raises(ValueError, match="Could not read the PDF"):
        extract_pdf(b"This is not a PDF")


def test_extract_pdf_rejects_empty_content():
    with pytest.raises(ValueError):
        extract_pdf(b"")


def test_extract_pdf_with_text():
    buffer = BytesIO()

    pdf = canvas.Canvas(buffer)
    pdf.drawString(100, 750, "Hello Sentinel AI")
    pdf.save()

    extracted_text = extract_pdf(buffer.getvalue())

    assert "Hello Sentinel AI" in extracted_text
