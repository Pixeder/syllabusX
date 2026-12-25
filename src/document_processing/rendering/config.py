"""Rendering configuration for the PDF renderer.

The :class:`RenderConfig` holds validated rendering parameters, resource
limits, and output settings. It is intentionally independent of pypdfium2
so it can be constructed, serialized, and reused without coupling callers
to the PDF library.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RenderConfig(BaseModel):
    """Validated rendering parameters, resource limits, and output settings.

    Parameters
    ----------
    dpi:
        Render resolution in dots per inch. Must be positive.
    image_format:
        Output image format. One of ``"PNG"``, ``"JPEG"``, ``"TIFF"``,
        ``"BMP"``. Normalized to uppercase.
    color_mode:
        Output color mode. One of ``"RGB"``, ``"RGBA"``, ``"L"`` (grayscale),
        ``"CMYK"``. Normalized to uppercase.
    additional_rotation:
        Extra rotation applied to each page, in degrees. One of 0, 90, 180, 270.
    rendering_concurrency:
        Maximum number of pages rendered concurrently. Must be >= 1.
    max_in_memory_page_buffer:
        Maximum number of pages kept in memory at once. Must be >= 1.
    max_dimensions:
        Optional ``(width, height)`` cap in pixels. Rendered pages exceeding
        either dimension are scaled down to fit within the bounds.
    max_pixel_count:
        Optional cap on total pixels per page. Rendered pages exceeding this
        count are scaled down.
    output_destination:
        Optional directory or file path for rendered output.
    page_range:
        Optional ``(start_page, end_page)`` 1-based inclusive range of pages
        to render. ``start_page`` must be >= 1 and <= ``end_page``.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    dpi: int = Field(200, gt=0, description="Render resolution in DPI.")
    image_format: str = Field("PNG", description="Output image format.")
    color_mode: str = Field("RGB", description="Output color mode.")
    additional_rotation: int = Field(0, description="Extra rotation in degrees.")
    rendering_concurrency: int = Field(
        1, ge=1, description="Max concurrent page renders."
    )
    max_in_memory_page_buffer: int = Field(
        1, ge=1, description="Max pages in memory at once."
    )
    max_dimensions: tuple[int, int] | None = Field(
        None, description="Optional (width, height) pixel cap."
    )
    max_pixel_count: int | None = Field(
        None, gt=0, description="Optional max pixel count per page."
    )
    output_destination: Path | None = Field(
        None, description="Output directory or file path."
    )
    page_range: tuple[int, int] | None = Field(
        None, description="Optional 1-based inclusive (start, end) page range."
    )

    _SUPPORTED_FORMATS: ClassVar[frozenset[str]] = frozenset(
        {"PNG", "JPEG", "TIFF", "BMP"}
    )
    _SUPPORTED_MODES: ClassVar[frozenset[str]] = frozenset(
        {"RGB", "RGBA", "L", "CMYK"}
    )
    _VALID_ROTATIONS: ClassVar[frozenset[int]] = frozenset({0, 90, 180, 270})

    @field_validator("image_format")
    @classmethod
    def _validate_format(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in cls._SUPPORTED_FORMATS:
            raise ValueError(
                f"Unsupported image format '{value}'. "
                f"Allowed: {sorted(cls._SUPPORTED_FORMATS)}"
            )
        return normalized

    @field_validator("color_mode")
    @classmethod
    def _validate_color_mode(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in cls._SUPPORTED_MODES:
            raise ValueError(
                f"Unsupported color mode '{value}'. "
                f"Allowed: {sorted(cls._SUPPORTED_MODES)}"
            )
        return normalized

    @field_validator("additional_rotation")
    @classmethod
    def _validate_rotation(cls, value: int) -> int:
        if value not in cls._VALID_ROTATIONS:
            raise ValueError(
                f"Invalid rotation {value}. Allowed: {sorted(cls._VALID_ROTATIONS)}"
            )
        return value

    @field_validator("max_dimensions")
    @classmethod
    def _validate_dimensions(
        cls, value: tuple[int, int] | None
    ) -> tuple[int, int] | None:
        if value is None:
            return None
        width, height = value
        if width <= 0 or height <= 0:
            raise ValueError(
                f"max_dimensions must be positive, got ({width}, {height})"
            )
        return (int(width), int(height))

    @field_validator("page_range")
    @classmethod
    def _validate_page_range(
        cls, value: tuple[int, int] | None
    ) -> tuple[int, int] | None:
        if value is None:
            return None
        start, end = value
        if start < 1:
            raise ValueError(
                f"page_range start must be >= 1, got {start}"
            )
        if end < start:
            raise ValueError(
                f"page_range end ({end}) must be >= start ({start})"
            )
        return (int(start), int(end))

    @field_validator("output_destination", mode="before")
    @classmethod
    def _coerce_output_destination(cls, value) -> Path | None:
        if value is None:
            return None
        return Path(value)
