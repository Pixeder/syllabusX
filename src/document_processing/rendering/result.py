"""Structured results for PDF page rendering.

The :class:`RenderResult` describes the outcome of rendering a single PDF
page to an image artifact. It deliberately does **not** hold the rendered
image buffer, so results are lightweight, serializable, and safe to pass
between modules or persist for reproducibility without coupling callers
to pypdfium2 or any image library.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RenderResult(BaseModel):
    """Outcome of rendering a single PDF page.

    Parameters
    ----------
    page_number:
        One-based index of the rendered page.
    output_path:
        Path to the rendered image artifact, if one was written.
    width:
        Rendered image width in pixels.
    height:
        Rendered image height in pixels.
    dpi:
        Render resolution used, in dots per inch.
    image_format:
        Output image format (e.g. ``"PNG"``).
    file_size_bytes:
        Size of the rendered artifact on disk, in bytes.
    rendering_duration_seconds:
        Time spent rendering the page, in seconds.
    status:
        Rendering outcome. One of ``"pending"``, ``"success"``, ``"failed"``,
        ``"skipped"``.
    errors:
        Human-readable error messages, if any occurred during rendering.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    _VALID_STATUSES: ClassVar[frozenset[str]] = frozenset(
        {"pending", "success", "failed", "skipped"}
    )

    page_number: int = Field(ge=1, description="One-based page number.")
    output_path: str | None = Field(
        None, description="Storage-independent URI of the rendered artifact."
    )
    width: int = Field(
        0, ge=0, description="Rendered image width in pixels."
    )
    height: int = Field(
        0, ge=0, description="Rendered image height in pixels."
    )
    dpi: int = Field(
        200, gt=0, description="Render resolution in DPI."
    )
    image_format: str = Field(
        "PNG", description="Output image format."
    )
    file_size_bytes: int = Field(
        0, ge=0, description="Artifact size on disk in bytes."
    )
    rendering_duration_seconds: float = Field(
        0.0, ge=0.0, description="Rendering time in seconds."
    )
    status: str = Field(
        "pending", description="Rendering outcome status."
    )
    errors: list[str] = Field(
        default_factory=list,
        description="Error messages encountered during rendering.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal warnings encountered during rendering "
        "(e.g. DPI reduced due to resource limits).",
    )

    @field_validator("image_format")
    @classmethod
    def _validate_format(cls, value: str) -> str:
        normalized = value.strip().upper()
        allowed = frozenset({"PNG", "JPEG", "TIFF", "BMP"})
        if normalized not in allowed:
            raise ValueError(
                f"Unsupported image format '{value}'. Allowed: {sorted(allowed)}"
            )
        return normalized

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in cls._VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{value}'. Allowed: {sorted(cls._VALID_STATUSES)}"
            )
        return normalized

    @property
    def is_successful(self) -> bool:
        """Return ``True`` when rendering completed without errors."""
        return self.status == "success" and not self.errors

    def summary(self) -> str:
        """Return a short human-readable summary of the result."""
        return (
            f"page {self.page_number}: {self.status} "
            f"({self.width}x{self.height} @ {self.dpi} DPI, "
            f"{self.file_size_bytes} bytes, "
            f"{self.rendering_duration_seconds:.3f}s)"
        )
