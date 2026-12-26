"""Quality analysis configuration for the Image Quality Analyzer.

The :class:`QualityConfig` holds validated, serializable analysis settings for
the image quality analyzer. It is intentionally independent of pypdfium2,
Pillow, and OpenCV so it can be constructed, serialized, and reused without
coupling callers to any image library.

Only Q1–Q3 metrics are enabled by default. Reserved fields for later milestones
(Q5 illumination grid, Q8 advanced analysis) are present but inactive unless
explicitly switched on.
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
        Reserved for Q5 (regional illumination). Positive integers, inactive
        unless advanced analysis is enabled.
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
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    _SUPPORTED_METRICS: ClassVar[frozenset[str]] = frozenset(
        {"resolution", "blur", "contrast", "brightness"}
    )
    _RESERVED_METRICS: ClassVar[frozenset[str]] = frozenset(
        {"foreground", "blank", "illumination", "skew"}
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
        4, ge=1, description="Reserved for Q5: illumination grid rows."
    )
    illumination_grid_cols: int = Field(
        4, ge=1, description="Reserved for Q5: illumination grid columns."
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
