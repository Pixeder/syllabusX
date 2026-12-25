"""Modular PDF inspection built on top of pypdfium2.

The :class:`PdfInspector` class answers questions such as:

* Is the PDF readable / valid?
* Is it encrypted?
* What is its document metadata (title, author, producer, dates)?
* How many pages, what size, what rotation?
* Do pages contain native text and/or embedded images?
* What is the effective resolution (DPI) of embedded images?

The class is designed for reuse: instantiate it once and call :meth:`inspect`
for a full report, or call the smaller helpers (``is_valid``, ``is_encrypted``,
``get_metadata``, ``inspect_page``) individually. Results are returned as
plain Pydantic models (see :mod:`models`) so they can be serialized and
passed around without coupling callers to pypdfium2.

Example::

    from document_processing.inspection import PdfInspector

    inspector = PdfInspector("document.pdf")
    result = inspector.inspect()
    print(result.summary())
    for page in result.pages:
        print(page.page_number, page.size_points, page.rotation_degrees)

    # Or use helpers standalone:
    with PdfInspector("document.pdf") as inspector:
        if inspector.is_encrypted():
            print("Skipping encrypted PDF")
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .models import ImageInfo, PageInfo, PdfInspectionResult

try:  # pragma: no cover - pypdfium2 is an optional runtime dependency
    import pypdfium2 as pdfium
except Exception:  # pragma: no cover
    pdfium = None  # type: ignore[assignment]


class PdfInspector:
    """Inspect a single PDF file for validity, encryption, metadata, and page content.

    Parameters
    ----------
    pdf_path:
        Path to the PDF file to inspect. Accepts a string or :class:`pathlib.Path`.
    lazy:
        If ``True`` (default), the document is opened only when first needed.
        If ``False``, the document is opened in the constructor.
    """

    def __init__(self, pdf_path: str | Path, lazy: bool = True) -> None:
        if pdfium is None:  # pragma: no cover
            raise ImportError(
                "pypdfium2 is required for PdfInspector. Install it with: "
                "uv add pypdfium2"
            )

        self._pdf_path = str(pdf_path)
        self._path_obj = Path(self._pdf_path)
        self._doc: Any = None
        self._opened = False

        if not lazy:
            self.open()

    # ------------------------------------------------------------------ #
    # Context manager / lifecycle
    # ------------------------------------------------------------------ #
    def __enter__(self) -> PdfInspector:
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def open(self) -> None:
        """Open the PDF document (idempotent)."""
        if self._opened:
            return
        if not self._path_obj.exists():
            raise FileNotFoundError(f"PDF not found: {self._pdf_path}")
        self._doc = pdfium.PdfDocument(self._pdf_path)
        self._opened = True

    def close(self) -> None:
        """Close the underlying document if it is open."""
        if self._opened and self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
        self._doc = None
        self._opened = False

    @property
    def doc(self) -> Any:
        """Return the open pypdfium2 document, opening it lazily if needed."""
        if not self._opened:
            self.open()
        return self._doc  # type: ignore[return-value]

    # ------------------------------------------------------------------ #
    # Top-level checks
    # ------------------------------------------------------------------ #
    def is_valid(self) -> bool:
        """Return ``True`` if the PDF opens without error."""
        try:
            self.open()
            return True
        except Exception:
            return False

    def is_encrypted(self) -> bool:
        """Return ``True`` if the PDF is encrypted / password-protected."""
        try:
            doc = self.doc
            return bool(getattr(doc, "is_encrypted", False))
        except Exception:
            return False

    # ------------------------------------------------------------------ #
    # Metadata
    # ------------------------------------------------------------------ #
    def get_metadata(self) -> dict[str, Any]:
        """Return document metadata as a dict."""
        try:
            doc = self.doc
            # pypdfium2 exposes metadata either as an attribute or a method.
            meta = getattr(doc, "metadata", None)
            if meta is None and hasattr(doc, "get_metadata"):
                meta = doc.get_metadata()
            if meta is None:
                return {}
            if isinstance(meta, dict):
                return {str(k): v for k, v in meta.items()}
            return {"metadata": str(meta)}
        except Exception:
            return {}

    # ------------------------------------------------------------------ #
    # Per-page inspection
    # ------------------------------------------------------------------ #
    def inspect_page(self, page_index: int) -> PageInfo:
        """Inspect a single page by zero-based index."""
        doc = self.doc
        try:
            page = doc[page_index]
        except Exception as exc:
            return PageInfo(
                page_number=page_index + 1,
                errors=[f"Could not load page {page_index + 1}: {exc}"],
            )

        page_info = PageInfo(page_number=page_index + 1)

        # Page size in points.
        try:
            w, h = page.get_size()
            page_info.size_points = [float(w), float(h)]
        except Exception:
            page_info.size_points = []

        # Rotation.
        try:
            page_info.rotation_degrees = int(getattr(page, "get_rotation", lambda: 0)())
        except Exception:
            page_info.rotation_degrees = 0

        # Native text.
        try:
            text = page.text_get() if hasattr(page, "text_get") else ""
            if isinstance(text, str):
                page_info.text_char_count = len(text)
                page_info.has_native_text = bool(text.strip())
        except Exception:
            page_info.text_char_count = 0
            page_info.has_native_text = False

        # Embedded images + DPI.
        images: list[ImageInfo] = []
        try:
            page_images = page.get_images() if hasattr(page, "get_images") else []
            for idx, img in enumerate(page_images):
                images.append(self._build_image_info(idx, img, page_info.size_points))
        except Exception:
            images = []

        page_info.images = images
        page_info.image_count = len(images)
        page_info.has_images = len(images) > 0

        if images:
            dpix = [im.dpi_x for im in images if im.dpi_x is not None]
            dpiy = [im.dpi_y for im in images if im.dpi_y is not None]
            all_dpi = dpix + dpiy
            if all_dpi:
                page_info.max_dpi = max(all_dpi)
                page_info.avg_dpi = sum(all_dpi) / len(all_dpi)

        return page_info

    # ------------------------------------------------------------------ #
    # Full inspection
    # ------------------------------------------------------------------ #
    def inspect(self) -> PdfInspectionResult:
        """Run a full inspection of the PDF and return a structured result."""
        result = PdfInspectionResult(
            file_path=str(self._path_obj.resolve()),
            file_name=self._path_obj.name,
        )

        # File size.
        try:
            result.file_size_bytes = self._path_obj.stat().st_size
        except Exception:
            result.file_size_bytes = 0

        # Validity.
        try:
            self.open()
            result.is_valid = True
        except Exception as exc:
            result.errors.append(f"Could not open PDF: {exc}")
            return result

        # Encryption.
        try:
            result.is_encrypted = bool(getattr(self._doc, "is_encrypted", False))
            if result.is_encrypted:
                result.encryption_details = "PDF is encrypted / password-protected"
        except Exception as exc:
            result.warnings.append(f"Could not determine encryption: {exc}")

        result.is_readable = result.is_valid and not result.is_encrypted

        # Page count.
        try:
            result.page_count = len(self._doc)
        except Exception as exc:
            result.warnings.append(f"Could not determine page count: {exc}")

        # Document metadata.
        result.metadata = self.get_metadata()

        # Per-page details.
        all_dpi: list[float] = []
        for i in range(result.page_count):
            try:
                page_info = self.inspect_page(i)
                result.pages.append(page_info)
                if page_info.max_dpi is not None:
                    all_dpi.append(page_info.max_dpi)
            except Exception as exc:
                result.warnings.append(f"Could not inspect page {i + 1}: {exc}")

        result.has_any_native_text = any(p.has_native_text for p in result.pages)
        result.has_any_images = any(p.has_images for p in result.pages)

        if all_dpi:
            result.overall_max_dpi = max(all_dpi)
            result.overall_avg_dpi = sum(all_dpi) / len(all_dpi)

        return result

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _build_image_info(
        index: int, img: Any, page_size: list[float]
    ) -> ImageInfo:
        """Build an :class:`ImageInfo` from a pypdfium2 image object."""
        info = ImageInfo(index=index)

        # Pixel dimensions.
        try:
            info.width_px = int(getattr(img, "get_width", lambda: None)() or 0) or None
        except Exception:
            info.width_px = None
        try:
            info.height_px = (
                int(getattr(img, "get_height", lambda: None)() or 0) or None
            )
        except Exception:
            info.height_px = None

        # Bounding box in points.
        try:
            bbox = getattr(img, "bbox", None) or getattr(img, "get_bbox", lambda: [])()
            if bbox:
                info.bbox = [float(v) for v in bbox]
        except Exception:
            info.bbox = []

        # Colorspace / depth.
        try:
            info.colorspace = str(getattr(img, "colorspace", "") or "")
        except Exception:
            info.colorspace = ""
        try:
            info.bits_per_component = (
                int(getattr(img, "bits_per_component", 0) or 0) or None
            )
        except Exception:
            info.bits_per_component = None

        # DPI from pixel size vs. point size (1 inch = 72 points).
        if info.width_px and info.height_px and len(info.bbox) == 4:
            x0, y0, x1, y1 = info.bbox
            pt_w = max(x1 - x0, 1.0)
            pt_h = max(y1 - y0, 1.0)
            if pt_w > 0 and pt_h > 0:
                info.dpi_x = (info.width_px / pt_w) * 72.0
                info.dpi_y = (info.height_px / pt_h) * 72.0

        return info
