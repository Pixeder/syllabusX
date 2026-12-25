"""Pydantic data models for PDF inspection results.

These models are intentionally independent of pypdfium2 so the inspection
results can be serialized, compared, and reused across modules and classes
without coupling callers to the PDF library.
"""


from pydantic import BaseModel, ConfigDict, Field


class ImageInfo(BaseModel):
    """Describes a single embedded image on a PDF page."""

    index: int = Field(..., description="Zero-based index of the image on the page.")
    bbox: list[float] = Field(
        default_factory=list,
        description="Image bounding box in PDF points [x0, y0, x1, y1].",
    )
    width_px: int | None = Field(
        None, description="Image width in pixels, if available."
    )
    height_px: int | None = Field(
        None, description="Image height in pixels, if available."
    )
    dpi_x: float | None = Field(
        None, description="Horizontal DPI computed from pixel size vs. point size."
    )
    dpi_y: float | None = Field(
        None, description="Vertical DPI computed from pixel size vs. point size."
    )
    colorspace: str | None = Field(
        None, description="Image colorspace name, if available."
    )
    bits_per_component: int | None = Field(
        None, description="Bits per component, if available."
    )


class PageInfo(BaseModel):
    """Describes a single PDF page."""

    page_number: int = Field(..., description="One-based page number.")
    size_points: list[float] = Field(
        default_factory=list,
        description="Page size in PDF points [width, height].",
    )
    rotation_degrees: int = Field(
        0, description="Page rotation in degrees (0, 90, 180, 270)."
    )
    has_native_text: bool = Field(
        False, description="Whether the page contains extractable native text."
    )
    text_char_count: int = Field(
        0, description="Number of characters of native text on the page."
    )
    has_images: bool = Field(
        False, description="Whether the page contains embedded images."
    )
    image_count: int = Field(
        0, description="Number of embedded images on the page."
    )
    images: list[ImageInfo] = Field(
        default_factory=list, description="Details of each embedded image."
    )
    errors: list[str] = Field(
        default_factory=list,
        description="Errors encountered while inspecting this page.",
    )
    max_dpi: float | None = Field(
        None, description="Maximum DPI among images on this page."
    )
    avg_dpi: float | None = Field(
        None, description="Average DPI among images on this page."
    )


class PdfInspectionResult(BaseModel):
    """Structured result of inspecting a single PDF file."""

    file_path: str = Field(..., description="Absolute path of the inspected PDF.")
    file_name: str = Field(..., description="Base file name of the PDF.")
    file_size_bytes: int = Field(0, description="File size in bytes.")
    is_valid: bool = Field(False, description="Whether the PDF opened without error.")
    is_readable: bool = Field(
        False, description="Whether the PDF is readable (valid and not encrypted)."
    )
    is_encrypted: bool = Field(
        False, description="Whether the PDF is encrypted/password-protected."
    )
    encryption_details: str | None = Field(
        None, description="Human-readable encryption description, if any."
    )
    page_count: int = Field(0, description="Total number of pages.")
    metadata: dict = Field(
        default_factory=dict,
        description="Document metadata (title, author, producer, dates, etc.).",
    )
    pages: list[PageInfo] = Field(
        default_factory=list, description="Per-page inspection details."
    )
    has_any_native_text: bool = Field(
        False, description="Whether any page contains native text."
    )
    has_any_images: bool = Field(
        False, description="Whether any page contains embedded images."
    )
    overall_max_dpi: float | None = Field(
        None, description="Maximum DPI observed across all pages."
    )
    overall_avg_dpi: float | None = Field(
        None, description="Average DPI observed across all pages with images."
    )
    errors: list[str] = Field(
        default_factory=list,
        description="Non-fatal errors encountered during inspection.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Warnings encountered during inspection.",
    )

    model_config = ConfigDict(arbitrary_types_allowed=True)

    def summary(self) -> str:
        """Return a short human-readable summary of the inspection."""
        return (
            f"{self.file_name}: {self.page_count} page(s), "
            f"encrypted={self.is_encrypted}, "
            f"native_text={self.has_any_native_text}, "
            f"images={self.has_any_images}"
        )
