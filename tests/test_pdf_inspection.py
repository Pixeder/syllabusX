"""Tests for the PDF inspection module.

Run these from WSL (where uv and pypdfium2 are installed):

    cd /mnt/d/coding/SyllabusX
    source .venv/bin/activate
    pytest tests/test_pdf_inspection.py -v
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from document_processing.inspection import PdfInspector, PdfInspectionResult

SAMPLE_PDF = Path(__file__).parent / "sample.pdf"


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
def inspector() -> PdfInspector:
    return PdfInspector(SAMPLE_PDF)


@pytest.fixture
def result(inspector: PdfInspector) -> PdfInspectionResult:
    return inspector.inspect()


# --------------------------------------------------------------------------- #
# Validity / readability
# --------------------------------------------------------------------------- #
def test_sample_pdf_exists() -> None:
    assert SAMPLE_PDF.exists(), f"sample.pdf not found at {SAMPLE_PDF}"
    assert SAMPLE_PDF.stat().st_size > 0, "sample.pdf is empty"


def test_is_valid(inspector: PdfInspector) -> None:
    assert inspector.is_valid() is True, "sample.pdf should be a valid PDF"


def test_is_readable(result: PdfInspectionResult) -> None:
    assert result.is_valid is True
    assert result.is_readable is True


def test_is_encrypted(result: PdfInspectionResult) -> None:
    # sample.pdf is expected to be unencrypted; adjust if your file is encrypted.
    assert result.is_encrypted is False
    assert result.encryption_details is None or "encrypted" not in (
        result.encryption_details or ""
    ).lower()


# --------------------------------------------------------------------------- #
# Document metadata
# --------------------------------------------------------------------------- #
def test_page_count(result: PdfInspectionResult) -> None:
    assert result.page_count > 0, "sample.pdf should contain at least one page"


def test_metadata_keys(result: PdfInspectionResult) -> None:
    # Metadata may be empty for some PDFs, but when present it should be a dict.
    assert isinstance(result.metadata, dict)


def test_file_size(result: PdfInspectionResult) -> None:
    expected = SAMPLE_PDF.stat().st_size
    assert result.file_size_bytes == expected


# --------------------------------------------------------------------------- #
# Per-page inspection
# --------------------------------------------------------------------------- #
def test_pages_have_numbers(result: PdfInspectionResult) -> None:
    for i, page in enumerate(result.pages):
        assert page.page_number == i + 1


def test_pages_have_size(result: PdfInspectionResult) -> None:
    for page in result.pages:
        assert len(page.size_points) == 2
        assert page.size_points[0] > 0
        assert page.size_points[1] > 0


def test_pages_have_rotation(result: PdfInspectionResult) -> None:
    for page in result.pages:
        assert page.rotation_degrees in (0, 90, 180, 270)


def test_native_text_detection(result: PdfInspectionResult) -> None:
    for page in result.pages:
        assert isinstance(page.has_native_text, bool)
        assert isinstance(page.text_char_count, int)
        assert page.text_char_count >= 0


def test_image_detection(result: PdfInspectionResult) -> None:
    for page in result.pages:
        assert isinstance(page.has_images, bool)
        assert isinstance(page.image_count, int)
        assert page.image_count >= 0
        assert len(page.images) == page.image_count


def test_image_dpi(result: PdfInspectionResult) -> None:
    for page in result.pages:
        for image in page.images:
            assert isinstance(image.index, int)
            assert image.index >= 0
            if image.dpi_x is not None:
                assert image.dpi_x > 0
            if image.dpi_y is not None:
                assert image.dpi_y > 0


# --------------------------------------------------------------------------- #
# Aggregated results
# --------------------------------------------------------------------------- #
def test_has_any_native_text(result: PdfInspectionResult) -> None:
    assert result.has_any_native_text == any(
        p.has_native_text for p in result.pages
    )


def test_has_any_images(result: PdfInspectionResult) -> None:
    assert result.has_any_images == any(p.has_images for p in result.pages)


def test_summary_returns_string(result: PdfInspectionResult) -> None:
    summary = result.summary()
    assert isinstance(summary, str)
    assert result.file_name in summary


# --------------------------------------------------------------------------- #
# Error handling
# --------------------------------------------------------------------------- #
def test_nonexistent_pdf() -> None:
    inspector = PdfInspector(Path(__file__).parent / "does_not_exist.pdf")
    assert inspector.is_valid() is False
    result = inspector.inspect()
    assert result.is_valid is False
    assert len(result.errors) > 0


# --------------------------------------------------------------------------- #
# Reusability: call helpers individually
# --------------------------------------------------------------------------- #
def test_helpers_standalone(inspector: PdfInspector) -> None:
    """Helpers should work independently of a full inspect() call."""
    assert inspector.is_valid() is True
    assert isinstance(inspector.is_encrypted(), bool)
    assert isinstance(inspector.get_metadata(), dict)

    # inspect_page returns a PageInfo for the first page.
    page = inspector.inspect_page(0)
    assert isinstance(page, __import__(
        "document_processing.inspection.models", fromlist=["PageInfo"]
    ).PageInfo)
    assert page.page_number == 1
