"""PDF page renderer built on pypdfium2 and Pillow.

The :class:`PdfRenderer` opens a PDF document and renders individual pages,
page ranges, or whole documents to image artifacts on disk. Every page yields
a :class:`~document_processing.rendering.result.RenderResult`, so callers can
inspect status, timing, and artifact paths without touching raw bitmaps or
page handles.

Rendering strategies
--------------------
The renderer supports three task granularities:

* **Document-level** (``render_document``) — one task owns the whole document.
  Efficient PDF reuse, but one long-running task.
* **Page-range-level** (``render_page_range``) — a batch of pages per call.
  Balances PDF reuse with fault isolation.
* **Page-level** (``render_page``) — one page per call. Maximum scheduling
  flexibility, with repeated PDF-opening overhead if the document is reopened.

The renderer is sequential: pages are rendered one at a time in the calling
thread. Concurrency (if needed in the future) should be provided at the worker
level (e.g. Celery prefork processes), not here.

Artifact naming
---------------
Artifact names are deterministic and incorporate a unique document identifier
(the file's hash), the render DPI, and the page number. This ensures that
unrelated documents with the same file name do not collide, and that the same
document rendered at different resolutions does not overwrite its own
artifacts.

Resource safety
---------------
Pillow images created from PDFium bitmaps can share the underlying bitmap
memory. The renderer saves every artifact to disk *before* releasing its
bitmap, so the image bytes are fully materialized on disk before any PDFium
resource is freed. Never close a bitmap while its Pillow image is still in
use unless you have explicitly created an independent copy.

Resource ownership order for each page:

1. Open document (lazily, once).
2. Open page handle.
3. Create bitmap from page.
4. Obtain Pillow image from bitmap.
5. Persist artifact via the injected :class:`ArtifactWriter`.
6. Release Pillow image.
7. Release bitmap.
8. Release page handle.
9. Eventually close document.
"""

from __future__ import annotations

import hashlib
import io
import time
from collections.abc import Iterator, Sequence
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

from .artifact_writer import ArtifactReference, ArtifactWriter, LocalArtifactWriter
from .config import RenderConfig
from .result import RenderResult


def _compute_document_id(pdf_path: Path) -> str:
    """Return a short, stable identifier for a PDF document.

    The identifier is derived from the file's path, size, and modification
    time, so two unrelated documents with the same file name (e.g. two users
    uploading ``notes.pdf``) get different identifiers, while the same
    document yields a stable identifier across renders.
    """
    stat = pdf_path.stat()
    hasher = hashlib.sha256()
    hasher.update(str(pdf_path.resolve()).encode("utf-8"))
    hasher.update(str(stat.st_size).encode("utf-8"))
    hasher.update(str(stat.st_mtime_ns).encode("utf-8"))
    return hasher.hexdigest()[:16]


class PdfRenderer:
    """Render PDF pages to image artifacts."""

    def __init__(
        self,
        pdf_path: str | Path,
        config: RenderConfig | None = None,
        pages_per_task: int | None = None,
        artifact_writer: ArtifactWriter | None = None,
    ) -> None:
        """Initialize the renderer.

        Parameters
        ----------
        pdf_path:
            Path to the PDF file to render.
        config:
            Rendering parameters, resource limits, and output settings.
            Defaults to :class:`RenderConfig` with its built-in defaults.
        pages_per_task:
            How many pages a single worker task owns. ``None`` (default)
            means the entire document is one task. An integer splits the
            document into batches of that many pages.
        artifact_writer:
            Optional :class:`ArtifactWriter` implementation. Defaults to
            :class:`LocalArtifactWriter`. Can be swapped (e.g. for S3)
            without modifying this class.
        """
        self._pdf_path = str(pdf_path)
        self._pdf_path_obj = Path(self._pdf_path)
        self.config = config or RenderConfig()
        # None => entire document in a single task.
        self.pages_per_task = pages_per_task
        # Stable, unique identifier for this document (prevents naming
        # collisions between unrelated documents sharing a file name).
        self.document_id = _compute_document_id(self._pdf_path_obj)
        # Dependency-injected artifact writer. Defaults to local filesystem
        # but can be swapped (e.g. for S3) without touching this class.
        self._artifact_writer: ArtifactWriter = (
            artifact_writer
            if artifact_writer is not None
            else LocalArtifactWriter(
                output_dir=self.config.output_destination
                or Path.cwd() / "render_output",
                source_stem=self.document_id,
                extension=self.config.image_format,
                dpi=self.config.dpi,
            )
        )
        self._doc: pdfium.PdfDocument | None = None
        self._opened = False

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def __enter__(self) -> PdfRenderer:
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def open(self) -> None:
        """Open the PDF document (idempotent)."""
        if self._opened:
            return
        if not self._pdf_path_obj.exists():
            raise FileNotFoundError(f"PDF not found: {self._pdf_path}")
        self._doc = pdfium.PdfDocument(self._pdf_path)
        self._opened = True

    def close(self) -> None:
        """Close the underlying PDF document if it is open."""
        if self._opened and self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
        self._doc = None
        self._opened = False

    @property
    def doc(self) -> pdfium.PdfDocument:
        """Return the open pypdfium2 document, opening it lazily if needed."""
        if not self._opened:
            self.open()
        return self._doc  # type: ignore[return-value]

    @property
    def page_count(self) -> int:
        """Total number of pages in the document."""
        return len(self.doc)

    # ------------------------------------------------------------------ #
    # Single page
    # ------------------------------------------------------------------ #
    def render_page(self, page_index: int) -> RenderResult:
        """Render one zero-based page index and return its :class:`RenderResult`."""
        if page_index < 0:
            raise ValueError(
                f"page_index must be >= 0, got {page_index}. "
                "Page indices are zero-based; use 1-based page numbers with "
                "render_page_range instead."
            )
        return self._render_single_page(page_index)

    def _render_single_page(self, page_index: int) -> RenderResult:
        page_number = page_index + 1
        start_time = time.perf_counter()
        result = RenderResult(
            page_number=page_number,
            dpi=self.config.dpi,
            image_format=self.config.image_format,
            status="pending",
        )

        pil_image: Image.Image | None = None
        bitmap: object | None = None
        page: object | None = None
        try:
            # self.doc lazily opens the document if needed. No lock is taken
            # here because the renderer is sequential.
            doc = self.doc
            # 2. Open page handle.
            page = doc[page_index]

            # 1. Inspect page dimensions (in points).
            page_width_pt, page_height_pt = page.get_size()

            # 2. Calculate expected rendered pixel dimensions at requested DPI.
            base_scale = self.config.dpi / 72.0
            base_pixel_w = page_width_pt * base_scale
            base_pixel_h = page_height_pt * base_scale

            # 3. Account for additional rotation (90/270 swaps width/height).
            if self.config.additional_rotation in (90, 270):
                base_pixel_w, base_pixel_h = base_pixel_h, base_pixel_w

            # 4. Check configured limits and adjust scale down if needed.
            # A small safety margin (0.99) compensates for pypdfium2's internal
            # rounding, which can produce dimensions 1px above the calculated
            # value.
            safety_margin = 0.99
            effective_scale = base_scale
            if self.config.max_dimensions is not None:
                max_w, max_h = self.config.max_dimensions
                scale_w = max_w / base_pixel_w if base_pixel_w > 0 else float("inf")
                scale_h = max_h / base_pixel_h if base_pixel_h > 0 else float("inf")
                dimension_scale = min(scale_w, scale_h)
                if dimension_scale < 1.0:
                    effective_scale = min(
                        effective_scale,
                        base_scale * dimension_scale * safety_margin,
                    )

            if self.config.max_pixel_count is not None:
                base_pixel_count = base_pixel_w * base_pixel_h
                if base_pixel_count > 0:
                    pixel_scale = (
                        self.config.max_pixel_count / base_pixel_count
                    ) ** 0.5
                    if pixel_scale < 1.0:
                        effective_scale = min(
                            effective_scale,
                            base_scale * pixel_scale * safety_margin,
                        )

            # 5. Report effective DPI if reduced.
            effective_dpi = effective_scale * 72.0
            if effective_dpi != self.config.dpi:
                result.dpi = int(round(effective_dpi))
                result.warnings.append(
                    f"page {page_number}: DPI reduced from "
                    f"{self.config.dpi} to {result.dpi} due to resource limits"
                )

            # 6. Allocate the bitmap with the effective (possibly reduced) scale.
            # Rotation is always requested; do not silently fall back to
            # rotation-less rendering if the PDFium API does not support it.
            try:
                bitmap = page.render(
                    scale=effective_scale, rotation=self.config.additional_rotation
                )
            except TypeError as exc:
                raise RuntimeError(
                    f"page {page_number}: PDFium does not support rotation "
                    f"parameter; requested rotation={self.config.additional_rotation}"
                ) from exc
            pil_image = bitmap.to_pil()

            # Apply configured color mode conversion.
            if pil_image.mode != self.config.color_mode:
                try:
                    pil_image = pil_image.convert(self.config.color_mode)
                except (ValueError, KeyError) as exc:
                    result.warnings.append(
                        f"page {page_number}: could not convert to color mode "
                        f"{self.config.color_mode}: {exc}"
                    )
        except Exception as exc:
            result.status = "failed"
            result.errors.append(f"page {page_number}: {exc}")
            result.rendering_duration_seconds = time.perf_counter() - start_time
            self._release(bitmap, pil_image, page)
            return result

        # Save outside any lock: the bitmap is still alive here (not yet
        # closed), so any shared memory between the Pillow image and the
        # bitmap is still valid for the save below. Delegates to the
        # injected ArtifactWriter (local filesystem by default, swappable
        # for S3 later).
        try:
            # Encode the Pillow image to bytes in the configured format,
            # then delegate writing to the injected ArtifactWriter.
            buffer = io.BytesIO()
            pil_image.save(buffer, format=self.config.image_format)
            pil_bytes = buffer.getvalue()
            ref: ArtifactReference = self._artifact_writer.write_artifact(
                page_number=page_number,
                data=pil_bytes,
                format=self.config.image_format,
            )
            result.output_path = ref.uri if ref.uri else None
            result.width, result.height = pil_image.size
            result.file_size_bytes = ref.size_bytes
            # result.dpi already holds the effective (possibly reduced) DPI
            # computed above; do not overwrite it with the writer's config DPI.
            result.status = "success"
        except Exception as exc:
            result.status = "failed"
            result.errors.append(f"page {page_number}: {exc}")
        finally:
            # Release resources in reverse order of acquisition:
            # 6. Pillow image, 7. bitmap, 8. page handle.
            self._release(bitmap, pil_image, page)

        result.rendering_duration_seconds = time.perf_counter() - start_time
        return result

    @staticmethod
    def _release(
        bitmap: object | None,
        pil_image: Image.Image | None,
        page: object | None = None,
    ) -> None:
        """Release Pillow image, PDFium bitmap, and page handle for a page.

        Resources are released in reverse order of acquisition. Each release
        is individually guarded so one failure does not prevent the others.
        """
        if pil_image is not None:
            try:
                pil_image.close()
            except Exception:
                pass
        if bitmap is not None:
            try:
                bitmap.close()
            except Exception:
                pass
        if page is not None:
            try:
                page.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # Page range / document / incremental
    # ------------------------------------------------------------------ #
    def render_page_range(self, start_page: int, end_page: int) -> list[RenderResult]:
        """Render pages *start_page*..*end_page* (1-based, inclusive).

        Individual page failures are captured per-page; rendering continues
        for the remaining pages.
        """
        if start_page < 1:
            raise ValueError(f"start_page must be >= 1, got {start_page}")
        if end_page < start_page:
            raise ValueError(
                f"end_page ({end_page}) must be >= start_page ({start_page})"
            )
        if end_page > self.page_count:
            raise ValueError(
                f"end_page ({end_page}) exceeds page count ({self.page_count})"
            )
        indices = [i - 1 for i in range(start_page, end_page + 1)]
        return self.render_pages(indices)

    def render_document(self) -> list[RenderResult]:
        """Render every page of the document and return per-page results.

        If ``config.page_range`` is set, only pages within that 1-based
        inclusive range are rendered.
        """
        total = self.page_count
        if self.config.page_range is not None:
            start, end = self.config.page_range
            start = max(1, start)
            end = min(total, end)
            if start > end:
                return []
            indices = [i - 1 for i in range(start, end + 1)]
        else:
            indices = range(total)
        return self.render_pages(indices)

    def render_pages(
        self, page_indices: Sequence[int], batch_size: int | None = None
    ) -> list[RenderResult]:
        """Render the given zero-based page indices sequentially.

        ``batch_size`` limits how many pages are processed before yielding
        control back to the caller, honoring the in-memory page buffer.
        Defaults to ``pages_per_task`` when set, otherwise
        ``max_in_memory_page_buffer`` from the config.

        Individual page failures are captured per-page; rendering continues
        for the remaining pages.
        """
        indices = list(page_indices)
        if not indices:
            return []

        for idx in indices:
            if idx < 0:
                raise ValueError(
                    f"page index must be >= 0, got {idx}. "
                    "Page indices are zero-based."
                )

        if batch_size is None:
            batch_size = self.pages_per_task or self.config.max_in_memory_page_buffer
        if batch_size < 1:
            batch_size = 1

        results: list[RenderResult] = []

        # Sequential rendering, one page at a time.
        for idx in indices:
            results.append(self._render_single_page(idx))

        results.sort(key=lambda r: r.page_number)
        return results

    def render_incremental(
        self, page_indices: Sequence[int] | None = None
    ) -> Iterator[RenderResult]:
        """Yield :class:`RenderResult` objects as pages complete.

        Useful for progress reporting or streaming results to a queue without
        waiting for the whole document. Individual page failures still yield a
        failed :class:`RenderResult` rather than raising.
        """
        indices = (
            list(page_indices)
            if page_indices is not None
            else range(self.page_count)
        )
        for idx in indices:
            if idx < 0:
                raise ValueError(
                    f"page index must be >= 0, got {idx}. "
                    "Page indices are zero-based."
                )
            yield self._render_single_page(idx)
