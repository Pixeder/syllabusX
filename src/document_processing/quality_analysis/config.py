"""Quality analysis configuration for the Image Quality Analyzer.

The :class:`QualityConfig` holds validated, serializable analysis settings for
the image quality analyzer. It is intentionally independent of pypdfium2,
Pillow, and OpenCV so it can be constructed, serialized, and reused without
coupling callers to any image library.

Q1–Q3 metrics (resolution, blur, contrast, brightness) are controlled through
``enabled_metrics``. Q4 (foreground density / blank-page assessment) and Q5
(regional illumination) metrics are controlled through dedicated boolean flags
with documented, configurable thresholds.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class QualityConfig(BaseModel):
    """Validated, serializable analysis settings.

    Parameters
    ----------
    max_analysis_long_edge:
        Maximum analysis width or height in pixels. Images whose long edge
        exceeds this are downsampled (area interpolation, aspect ratio
        preserved). Small images are never upscaled. Must be positive.
    enabled_metrics:
        Metric names to compute. Q1–Q3 initial set is
        ``{"resolution", "blur", "contrast", "brightness"}``. Unknown or
        incompatible names are rejected.
    contrast_low_percentile / contrast_high_percentile:
        Lower and upper histogram percentiles used for contrast. Both must lie
        in ``[0, 100]`` and ``high`` must be >= ``low``.
    illumination_grid_rows / illumination_grid_cols:
        Grid dimensions for Q5 regional illumination estimation. Default 4x4.
    illumination_background_percentile:
        Percentile used to estimate local background brightness per tile.
        Default 90 (suitable for the light-paper assumption).
    advanced_analysis_enabled:
        Whether optional advanced analyses (e.g. skew) are allowed. Disabled by
        default for Q1–Q3.
    thresholds:
        Optional calibrated thresholds, keyed by metric name. Values must be
        numbers with documented units and direction; this module does not
        interpret them. Universal thresholds are deliberately not provided.
    config_version:
        Explicit version string for reproducibility of results produced with
        this configuration.
    foreground_enabled:
        Whether Q4 foreground-density estimation is enabled.
    blank_assessment_enabled:
        Whether Q4 blank-page status assessment is enabled.
    foreground_polarity:
        Foreground polarity assumption. ``"dark_on_light"`` treats pixels at or
        below the threshold as candidate foreground (dark ink on light paper).
        ``"light_on_dark"`` treats pixels at or above the threshold as foreground.
    foreground_threshold:
        Optional calibrated Otsu threshold override (0-255). If unset, Otsu's
        method is used automatically. Values must be integers in [0, 255].
    illumination_enabled:
        Whether Q5 regional illumination estimation is enabled.
    blank_foreground_ratio_max:
        Maximum foreground ratio for a page to be considered likely_blank.
        Fraction of analysis pixels in [0, 1]. Default 0.005 (0.5%).
    blank_contrast_max:
        Maximum contrast score for likely_blank. Default 0.03.
    blank_intensity_std_max:
        Maximum intensity standard deviation for likely_blank. Default 3.0.
    blank_blur_max:
        Maximum Laplacian variance for likely_blank. Default 5.0.
    blank_content_foreground_min:
        Minimum foreground ratio suggesting actual content. Default 0.02.
    blank_content_contrast_min:
        Minimum contrast score suggesting actual content. Default 0.08.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    _SUPPORTED_METRICS: ClassVar[frozenset[str]] = frozenset(
        {"resolution", "blur", "contrast", "brightness"}
    )
    _RESERVED_METRICS: ClassVar[frozenset[str]] = frozenset(
        {"foreground", "blank", "illumination", "skew"}
    )
    _VALID_POLARITIES: ClassVar[frozenset[str]] = frozenset(
        {"dark_on_light", "light_on_dark"}
    )

    max_analysis_long_edge: int = Field(
        1000, gt=0, description="Maximum analysis width or height in pixels."
    )
    enabled_metrics: list[str] = Field(
        default_factory=lambda: ["resolution", "blur", "contrast", "brightness"],
        description="Metric names to compute (Q1-Q3 initial set).",
    )
    contrast_low_percentile: float = Field(
        1.0, ge=0.0, le=100.0, description="Lower histogram percentile for contrast."
    )
    contrast_high_percentile: float = Field(
        99.0,
        ge=0.0,
        le=100.0,
        description="Upper histogram percentile for contrast.",
    )
    illumination_grid_rows: int = Field(
        4, ge=1, description="Q5: illumination grid rows."
    )
    illumination_grid_cols: int = Field(
        4, ge=1, description="Q5: illumination grid columns."
    )
    illumination_background_percentile: float = Field(
        90.0,
        ge=0.0,
        le=100.0,
        description="Q5: percentile used for local background brightness estimation.",
    )
    advanced_analysis_enabled: bool = Field(
        False, description="Whether optional advanced analyses are enabled."
    )
    thresholds: dict[str, Any] | None = Field(
        None,
        description="Optional calibrated thresholds keyed by metric name. "
        "Values must be numbers with documented units and direction.",
    )
    config_version: str = Field(
        "1.0.0", description="Configuration version for reproducibility."
    )
    # Q4: foreground density
    foreground_enabled: bool = Field(
        True, description="Whether Q4 foreground-density estimation is enabled."
    )
    blank_assessment_enabled: bool = Field(
        True, description="Whether Q4 blank-page status assessment is enabled."
    )
    foreground_polarity: str = Field(
        "dark_on_light", description="Q4: foreground polarity assumption."
    )
    foreground_threshold: int | None = Field(
        None,
        ge=0,
        le=255,
        description="Q4: optional calibrated Otsu threshold override (0-255).",
    )
    # Q5: regional illumination
    illumination_enabled: bool = Field(
        True, description="Whether Q5 regional illumination estimation is enabled."
    )
    # Blank assessment thresholds (documented, configurable)
    blank_foreground_ratio_max: float = Field(
        0.005,
        ge=0.0,
        le=1.0,
        description="Q4: max foreground ratio for likely_blank (fraction of pixels).",
    )
    blank_contrast_max: float = Field(
        0.03,
        ge=0.0,
        le=1.0,
        description="Q4: max contrast score for likely_blank.",
    )
    blank_intensity_std_max: float = Field(
        3.0,
        ge=0.0,
        description="Q4: max intensity standard deviation for likely_blank.",
    )
    blank_blur_max: float = Field(
        5.0,
        ge=0.0,
        description="Q4: max Laplacian variance for likely_blank.",
    )
    blank_illumination_max: float = Field(
        0.03,
        ge=0.0,
        le=1.0,
        description="Q4: max illumination score for likely_blank.",
    )
    blank_content_foreground_min: float = Field(
        0.02,
        ge=0.0,
        le=1.0,
        description="Q4: min foreground ratio suggesting actual content.",
    )
    blank_content_contrast_min: float = Field(
        0.08,
        ge=0.0,
        le=1.0,
        description="Q4: min contrast score suggesting actual content.",
    )

    @model_validator(mode="after")
    def _validate_percentile_order(self) -> QualityConfig:
        if self.contrast_high_percentile < self.contrast_low_percentile:
            raise ValueError(
                "contrast_high_percentile must be >= contrast_low_percentile "
                f"(low={self.contrast_low_percentile}, "
                f"high={self.contrast_high_percentile})"
            )
        return self

    @field_validator("enabled_metrics")
    @classmethod
    def _validate_enabled_metrics(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for name in value:
            key = name.strip().lower()
            if not key:
                raise ValueError("Metric names must not be empty.")
            if key in cls._RESERVED_METRICS:
                raise ValueError(
                    f"Metric '{name}' is reserved for a later milestone and "
                    "cannot be enabled yet."
                )
            if key not in cls._SUPPORTED_METRICS:
                raise ValueError(
                    f"Unsupported metric '{name}'. "
                    f"Allowed: {sorted(cls._SUPPORTED_METRICS)}"
                )
            if key in seen:
                raise ValueError(f"Duplicate metric '{name}' in enabled_metrics.")
            seen.add(key)
            normalized.append(key)
        return normalized

    @field_validator("thresholds")
    @classmethod
    def _validate_thresholds(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        for key, val in value.items():
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise ValueError(
                    f"Threshold for '{key}' must be a number, got {type(val).__name__}."
                )
        return value

    @field_validator("foreground_polarity")
    @classmethod
    def _validate_polarity(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in cls._VALID_POLARITIES:
            raise ValueError(
                f"Invalid foreground polarity '{value}'. "
                f"Allowed: {sorted(cls._VALID_POLARITIES)}"
            )
        return normalized
