"""Artifact writers for rendered PDF page images.

This module is intentionally independent of the
:class:`~document_processing.rendering.renderer.PdfRenderer` and of pypdfium2 /
Pillow. It defines a small :class:`ArtifactWriter` interface so the filesystem
implementation below can be swapped later (e.g. for S3) without touching the
renderer.

A writer turns raw rendered bytes into a durable artifact and returns a lightweight
:class:`ArtifactReference` describing where it landed. No image buffer is retained
by the reference — only metadata and a locator.
"""

from __future__ import annotations

import os
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ArtifactReference:
    """Lightweight locator for a rendered artifact.

    Deliberately holds no pixel data — only enough to find, read, or delete the
    artifact later, which keeps results portable across local disk and S3.
    """

    uri: str
    """Storage-independent URI of the artifact (filesystem path or object-store URI)."""
    page_number: int
    """One-based page number the artifact was rendered from."""
    size_bytes: int
    """Size of the artifact on disk / in the store, in bytes."""
    format: str
    """Image format of the artifact (e.g. ``"PNG"``)."""
    dpi: int | None = None
    """Effective render resolution in DPI, if known."""


class ArtifactWriter(ABC):
    """Interface for writing rendered page images to durable storage.

    Implementations are responsible for atomic writes, deterministic naming,
    and cleanup of abandoned temporary objects. Concrete subclasses must not
    depend on the PDF renderer.
    """

    @abstractmethod
    def write_artifact(
        self, page_number: int, data: bytes, format: str = "PNG"
    ) -> ArtifactReference:
        """Write *data* as the artifact for *page_number*.

        The write must be atomic: consumers must never observe a partially
        written artifact. Returns an :class:`ArtifactReference` locator.
        """
        raise NotImplementedError

    @abstractmethod
    def artifact_path(self, page_number: int) -> str:
        """Return the deterministic locator for *page_number*.

        The same page must always resolve to the same locator, so retries can
        target a specific page without ambiguity.
        """
        raise NotImplementedError

    @abstractmethod
    def read_artifact(self, uri: str) -> bytes:
        """Return the raw bytes of the artifact at *uri*."""
        raise NotImplementedError

    @abstractmethod
    def delete_artifact(self, uri: str) -> None:
        """Delete the artifact at *uri*, if it exists."""
        raise NotImplementedError

    @abstractmethod
    def artifact_exists(self, uri: str) -> bool:
        """Return ``True`` when an artifact exists at *uri*."""
        raise NotImplementedError

    @abstractmethod
    def cleanup_abandoned(self, pattern: str = ".render_tmp_*") -> int:
        """Remove leftover temporary objects matching *pattern*.

        Only temporary objects are removed; completed artifacts are never
        deleted by this method. Returns the number of objects removed.
        """
        raise NotImplementedError


class LocalArtifactWriter(ArtifactWriter):
    """Filesystem implementation of :class:`ArtifactWriter`.

    Writes rendered images to a local directory using a temp-file +
    :func:`os.replace` atomic commit, so consumers never read incomplete
    images. Artifact names are deterministic.
    """

    def __init__(
        self,
        output_dir: str | Path,
        source_stem: str = "document",
        extension: str = "png",
        dpi: int | None = None,
    ) -> None:
        """Initialize the local writer.

        Parameters
        ----------
        output_dir:
            Directory where artifacts are written. Created if it does not
            exist; treated strictly as a directory (never as a file path).
        source_stem:
            Stem used in deterministic artifact names (e.g. a document
            identifier, not a bare file name).
        extension:
            Output file extension, without the leading dot.
        dpi:
            Effective render resolution in DPI, embedded into artifact names
            so the same document rendered at different resolutions does not
            collide.
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.source_stem = source_stem
        self.extension = extension.lstrip(".")
        self.dpi = dpi

    # ------------------------------------------------------------------ #
    # Core write / locator
    # ------------------------------------------------------------------ #
    def artifact_path(self, page_number: int) -> str:
        """Return the deterministic filesystem path for *page_number*.

        The name incorporates the document identifier, DPI, and page number so
        that unrelated documents sharing a file name do not collide, and the
        same document rendered at different resolutions does not overwrite its
        own artifacts.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        dpi_suffix = f"_{self.dpi}dpi" if self.dpi is not None else ""
        return str(
            self.output_dir
            / f"{self.source_stem}{dpi_suffix}_p{page_number:04d}.{self.extension}"
        )

    def write_artifact(
        self, page_number: int, data: bytes, format: str = "PNG"
    ) -> ArtifactReference:
        """Atomically write *data* for *page_number* and return its reference."""
        final_path = Path(self.artifact_path(page_number))
        final_path.parent.mkdir(parents=True, exist_ok=True)

        # Write to a sibling temp file, then atomically replace the target so
        # consumers never observe a partially-written image.
        fd, tmp_name = tempfile.mkstemp(
            dir=final_path.parent,
            prefix=".render_tmp_",
            suffix=f".{self.extension}",
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_bytes(data)
            os.replace(tmp_path, final_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        size_bytes = final_path.stat().st_size
        return ArtifactReference(
            uri=str(final_path),
            page_number=page_number,
            size_bytes=size_bytes,
            format=format.upper(),
            dpi=self.dpi,
        )

    # ------------------------------------------------------------------ #
    # Read / delete / exists
    # ------------------------------------------------------------------ #
    def read_artifact(self, uri: str) -> bytes:
        """Return the raw bytes of the artifact at *uri*."""
        return Path(uri).read_bytes()

    def delete_artifact(self, uri: str) -> None:
        """Delete the artifact at *uri*, if it exists."""
        Path(uri).unlink(missing_ok=True)

    def artifact_exists(self, uri: str) -> bool:
        """Return ``True`` when an artifact exists at *uri*."""
        return Path(uri).exists()

    # ------------------------------------------------------------------ #
    # Cleanup
    # ------------------------------------------------------------------ #
    def cleanup_abandoned(
        self, pattern: str = ".render_tmp_*", max_age_seconds: float = 3600.0
    ) -> int:
        """Remove leftover temp files from the output directory.

        Only files older than *max_age_seconds* are removed, so a temp file
        that is currently being written by another process is not deleted.

        Returns the number of files removed.
        """
        if not self.output_dir.exists():
            return 0
        import time as _time

        now = _time.time()
        removed = 0
        for tmp in self.output_dir.glob(pattern):
            try:
                mtime = tmp.stat().st_mtime
                if now - mtime < max_age_seconds:
                    continue
                tmp.unlink()
                removed += 1
            except OSError:
                pass
        return removed

    # ------------------------------------------------------------------ #
    # Convenience helpers
    # ------------------------------------------------------------------ #
    def resolve_uri(self, uri: str) -> Path:
        """Return a :class:`pathlib.Path` for *uri* (local files only)."""
        return Path(uri)

    @property
    def root_uri(self) -> str:
        """Return the output directory URI."""
        return str(self.output_dir)

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"output_dir={self.output_dir!r}, "
            f"source_stem={self.source_stem!r}, "
            f"extension={self.extension!r})"
        )


def create_local_writer(
    output_dir: str | Path,
    source_stem: str | None = None,
    extension: str = "png",
    dpi: int | None = None,
) -> LocalArtifactWriter:
    """Factory for a :class:`LocalArtifactWriter`.

    If *source_stem* is not provided it defaults to ``"document"``.
    """
    return LocalArtifactWriter(
        output_dir=output_dir,
        source_stem=source_stem or "document",
        extension=extension,
        dpi=dpi,
    )
