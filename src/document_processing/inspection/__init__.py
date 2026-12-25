"""PDF inspection module for the document_processing package.

Public API:
    PdfInspector - inspect a PDF file for validity, encryption, metadata,
                   page geometry, rotation, native text, and embedded images.
    PdfInspectionResult - structured result of an inspection.
"""

from .models import ImageInfo, PageInfo, PdfInspectionResult
from .pdf_inspector import PdfInspector

__all__ = [
    "PdfInspector",
    "PdfInspectionResult",
    "PageInfo",
    "ImageInfo",
]
