"""Typed, lightweight results for the Image Quality Analyzer.

The :class:`QualityResult` records numerical quality measurements and analysis
status for a single page. It deliberately does **not** hold raw image pixels,
NumPy arrays, Pillow objects, or Base64 blobs, so results serialize cleanly
for workers or persistence.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QualityResult(BaseModel):
    """Lightweight quality measurements for a single page.

    Parameters
    ----------
    page_id:
        Optional stable page identifier supplied by the caller.
    page_number:
        Optional source page number, one-based, respecting the existing
        numbering convention used by the renderer.
    original_width_px / original_height_px:
        Actual input image dimensions before any analysis resizing.
    original_pixel_count:
        Width multiplied by height of the original image.
    analysis_width_px / analysis_height_px:
        Dimensions of the bounded analysis image after downsampling (if any).
    analysis_pixel_count:
        Total pixels in the analysis image.
    effective_render_dpi:
        Optional DPI supplied by the renderer; never inferred from pixels
        without a physical size.
    blur_score:
        Nonnegative Laplacian variance, or ``None`` when unavailable/failed.
    contrast_score:
        Normalized percentile range in ``[0, 1]``, or ``None``.
    intensity_std:
        Grayscale intensity standard deviation in pixel units, or ``None``.
    mean_brightness / median_brightness:
        Normalized mean / median intensity in ``[0, 1]``, or ``None``.
    foreground_ratio / blank_status:
        Reserved for Q4; ``None`` in Q1–Q3.
    illumination_score:
        Reserved for Q5; ``None`` in Q1–Q3.
    skew_angle_degrees / skew_reliable:
        Reserved for Q8; ``None`` in Q1–Q3.
    quality_flags:
        Observations supported by calibrated rules (none are defined in Q1–Q3;
        thresholds are deliberately not universal).
    metric_statuses:
        Per-metric status: ``"computed"``, ``"skipped"``, ``"unavailable"``, or
        ``"failed"``.
    analysis_duration_ms:
        Elapsed preparation and computation time in milliseconds, excluding
        image decode.
    metric_timings_ms:
        Optional per-metric diagnostic timings in milliseconds.
    config_version:
        Configuration version used to produce this result.
    status:
        Overall analysis outcome: ``"success"``, ``"partial"``, or ``"failed"``.
    errors:
        Structured error details, with page identity retained for diagnosis.
    warnings:
        Non-fatal warnings encountered during analysis.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    _VALID_STATUSES: ClassVar[frozenset[str]] = frozenset(
        {"success", "partial", "failed"}
    )
    _VALID_METRIC_STATUSES: ClassVar[frozenset[str]] = frozenset(
        {"computed", "skipped", "unavailable", "failed"}
    )

    page_id: str | None = Field(
        None, description="Optional stable page identifier supplied by the caller."
    )
    page_number: int | None = Field(
        None, ge=1, description="Optional one-based source page number."
    )
    original_width_px: int = Field(
        0, ge=0, description="Original input image width in pixels."
    )
    original_height_px: int = Field(
        0, ge=0, description="Original input image height in pixels."
    )
    original_pixel_count: int = Field(
        0, ge=0, description="Original width multiplied by height."
    )
    analysis_width_px: int = Field(
        0, ge=0, description="Analysis image width after bounded resizing."
    )
    analysis_height_px: int = Field(
        0, ge=0, description="Analysis image height after bounded resizing."
    )
    analysis_pixel_count: int = Field(
        0, ge=0, description="Analysis width multiplied by height."
    )
    effective_render_dpi: int | None = Field(
        None, gt=0, description="Effective render DPI supplied by the renderer."
    )
    blur_score: float | None = Field(
        None, description="Nonnegative Laplacian variance, or None."
    )
    contrast_score: float | None = Field(
        None, description="Normalized percentile range in [0, 1], or None."
    )
    intensity_std: float | None = Field(
        None, description="Grayscale intensity standard deviation, or None."
    )
    mean_brightness: float | None = Field(
        None, description="Normalized mean intensity in [0, 1], or None."
    )
    median_brightness: float | None = Field(
        None, description="Normalized median intensity in [0, 1], or None."
    )
    foreground_ratio: float | None = Field(
        None, description="Q4: normalized foreground ratio in [0, 1], or None."
    )
    foreground_threshold: int | None = Field(
        None,
        ge=0,
        le=255,
        description="Q4: Otsu or calibrated threshold used for foreground estimation.",
    )
    blank_status: str | None = Field(
        None,
        description="Q4: likely_blank / likely_non_blank / uncertain, or None.",
    )
    illumination_score: float | None = Field(
        None, description="Q5: regional illumination score in [0, 1], or None."
    )
    skew_angle_degrees: float | None = Field(
        None, description="Reserved for Q8: estimated skew angle."
    )
    skew_reliable: bool | None = Field(
        None, description="Reserved for Q8: skew reliability indicator."
    )
    quality_flags: list[str] = Field(
        default_factory=list,
        description="Observations supported by calibrated rules.",
    )
    metric_statuses: dict[str, str] = Field(
        default_factory=dict,
        description="Per-metric status: computed, skipped, unavailable, failed.",
    )
    analysis_duration_ms: float = Field(
        0.0, ge=0.0, description="Analysis time in ms, excluding decode."
    )
    metric_timings_ms: dict[str, float] = Field(
        default_factory=dict,
        description="Optional per-metric diagnostic timings in ms.",
    )
    config_version: str = Field(
        "1.0.0", description="Configuration version used."
    )
    status: str = Field(
        "failed", description="Overall outcome: success, partial, or failed."
    )
    errors: list[str] = Field(
        default_factory=list,
        description="Error details encountered during analysis.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal warnings encountered during analysis.",
    )

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in cls._VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{value}'. Allowed: {sorted(cls._VALID_STATUSES)}"
            )
        return normalized

    @field_validator("metric_statuses")
    @classmethod
    def _validate_metric_statuses(
        cls, value: dict[str, str]
    ) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key, val in value.items():
            normalized = str(val).strip().lower()
            if normalized not in cls._VALID_METRIC_STATUSES:
                raise ValueError(
                    f"Invalid metric status for '{key}': '{val}'. "
                    f"Allowed: {sorted(cls._VALID_METRIC_STATUSES)}"
                )
            cleaned[key] = normalized
        return cleaned

    @field_validator(
        "blur_score",
        "contrast_score",
        "intensity_std",
        "mean_brightness",
        "median_brightness",
        "foreground_ratio",
        "foreground_threshold",
        "illumination_score",
        "skew_angle_degrees",
        mode="after",
    )
    @classmethod
    def _validate_optional_score(cls, value: float | None) -> float | None:
        if value is None:
            return None
        import math

        if not math.isfinite(value):
            raise ValueError("Scores must be finite or None.")
        return value

    @field_validator("contrast_score", "mean_brightness", "median_brightness")
    @classmethod
    def _validate_unit_range(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if value < 0.0 or value > 1.0:
            raise ValueError(
                f"Score {value} is outside the allowed range [0, 1]."
            )
        return value

    @property
    def is_successful(self) -> bool:
        """Return ``True`` when analysis completed successfully."""
        return self.status == "success" and not self.errors

    @property
    def has_any_failed_metric(self) -> bool:
        """Return ``True`` when at least one enabled metric failed."""
        return any(
            status == "failed" for status in self.metric_statuses.values()
        )

    def summary(self) -> str:
        """Return a short human-readable summary of the result."""
        parts = [
            f"status={self.status}",
            f"duration={self.analysis_duration_ms:.1f}ms",
            f"original={self.original_width_px}x{self.original_height_px}",
            f"analysis={self.analysis_width_px}x{self.analysis_height_px}",
        ]
        if self.blur_score is not None:
            parts.append(f"blur={self.blur_score:.1f}")
        if self.contrast_score is not None:
            parts.append(f"contrast={self.contrast_score:.2f}")
        if self.mean_brightness is not None:
            parts.append(f"brightness={self.mean_brightness:.2f}")
        return " | ".join(parts)
