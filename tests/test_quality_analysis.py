"""Tests for the Image Quality Analyzer (Q1-Q3).

These tests exercise ``QualityConfig``, ``QualityResult``, ``QualityMetrics``
and ``ImageQualityAnalyzer`` using synthetic in-memory images. No PDF is
decoded, no artifact is written to disk, and no OCR/model is invoked.
"""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from document_processing.quality_analysis import (
    ImageQualityAnalyzer,
    QualityConfig,
    QualityMetrics,
    QualityResult,
)


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
def analyzer() -> ImageQualityAnalyzer:
    return ImageQualityAnalyzer()


@pytest.fixture
def config() -> QualityConfig:
    return QualityConfig()


# --------------------------------------------------------------------------- #
# Q1: QualityConfig
# --------------------------------------------------------------------------- #
def test_valid_config_accepted(config: QualityConfig) -> None:
    assert config.max_analysis_long_edge == 1000
    assert config.enabled_metrics == [
        "resolution",
        "blur",
        "contrast",
        "brightness",
    ]
    assert config.contrast_low_percentile == 1.0
    assert config.contrast_high_percentile == 99.0
    assert config.advanced_analysis_enabled is False
    assert config.thresholds is None
    assert config.config_version == "1.0.0"


def test_config_custom_values_accepted() -> None:
    cfg = QualityConfig(
        max_analysis_long_edge=750,
        enabled_metrics=["blur", "contrast"],
        contrast_low_percentile=5.0,
        contrast_high_percentile=95.0,
        advanced_analysis_enabled=False,
        config_version="1.1.0",
    )
    assert cfg.max_analysis_long_edge == 750
    assert cfg.enabled_metrics == ["blur", "contrast"]
    assert cfg.contrast_low_percentile == 5.0
    assert cfg.contrast_high_percentile == 95.0
    assert cfg.config_version == "1.1.0"


def test_config_rejects_nonpositive_long_edge() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(max_analysis_long_edge=0)
    with pytest.raises(ValidationError):
        QualityConfig(max_analysis_long_edge=-100)


def test_config_rejects_percentile_out_of_range() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(contrast_low_percentile=-1.0)
    with pytest.raises(ValidationError):
        QualityConfig(contrast_high_percentile=101.0)


def test_config_rejects_percentile_order() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(contrast_low_percentile=90.0, contrast_high_percentile=10.0)


def test_config_rejects_unknown_metric() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(enabled_metrics=["resolution", "notametric"])


def test_config_rejects_duplicate_metric() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(enabled_metrics=["blur", "blur"])


def test_config_rejects_reserved_metric() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(enabled_metrics=["skew"])


def test_config_rejects_non_numeric_threshold() -> None:
    with pytest.raises(ValidationError):
        QualityConfig(thresholds={"blur": "fast"})


def test_config_serializes(config: QualityConfig) -> None:
    data = config.model_dump()
    assert data["max_analysis_long_edge"] == 1000
    assert "resolution" in data["enabled_metrics"]
    assert data["config_version"] == "1.0.0"
    config.model_dump_json()  # must not raise


# --------------------------------------------------------------------------- #
# Q1: QualityResult
# --------------------------------------------------------------------------- #
def test_result_defaults() -> None:
    result = QualityResult(page_number=3)
    assert result.page_number == 3
    assert result.status == "failed"
    assert result.blur_score is None
    assert result.contrast_score is None
    assert result.mean_brightness is None
    assert result.metric_statuses == {}
    assert result.analysis_duration_ms >= 0.0


def test_result_status_validation() -> None:
    with pytest.raises(ValidationError):
        QualityResult(page_number=1, status="not_a_status")


def test_result_contrast_and_brightness_in_unit_range() -> None:
    with pytest.raises(ValidationError):
        QualityResult(page_number=1, contrast_score=1.5)
    with pytest.raises(ValidationError):
        QualityResult(page_number=1, mean_brightness=-0.1)
    # Boundary values are accepted.
    QualityResult(page_number=1, contrast_score=0.0, mean_brightness=1.0)


def test_result_none_score_not_zero() -> None:
    # A disabled/unavailable metric must be None, never 0.
    result = QualityResult(
        page_number=1, blur_score=None, contrast_score=None, mean_brightness=None
    )
    assert result.blur_score is None
    assert result.contrast_score is None
    assert result.mean_brightness is None


def test_result_serializes_without_image_data() -> None:
    result = QualityResult(
        page_number=2,
        status="success",
        blur_score=100.0,
        contrast_score=0.5,
        mean_brightness=0.2,
        analysis_duration_ms=12.5,
    )
    payload = result.model_dump()
    assert "blur_score" in payload
    # No pixels, arrays, or images anywhere in the serialized output.
    assert not any(
        isinstance(value, (np.ndarray, Image.Image)) for value in payload.values()
    )
    result.model_dump_json()  # must not raise


def test_result_summary_and_properties() -> None:
    result = QualityResult(page_number=1, status="success", blur_score=50.0)
    assert result.is_successful is True
    assert result.has_any_failed_metric is False
    assert "success" in result.summary()
    assert "blur=50.0" in result.summary()


# --------------------------------------------------------------------------- #
# Q2: Image preparation (via the analyzer)
# --------------------------------------------------------------------------- #
def test_original_input_unchanged(analyzer: ImageQualityAnalyzer) -> None:
    arr = np.random.default_rng(0).integers(0, 256, (200, 300), dtype=np.uint8)
    before = arr.copy()
    image = Image.fromarray(arr)
    analyzer.analyze(image)
    np.testing.assert_array_equal(arr, before)


def test_small_image_not_upscaled(analyzer: ImageQualityAnalyzer) -> None:
    image = Image.fromarray(np.zeros((100, 100), dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.analysis_width_px == 100
    assert result.analysis_height_px == 100


def test_downsample_preserves_aspect_ratio(analyzer: ImageQualityAnalyzer) -> None:
    # 2000 x 1000 (ratio 2.0), max long edge 1000 -> 1000 x 500.
    image = Image.fromarray(np.zeros((1000, 2000), dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.analysis_width_px == 1000
    assert result.analysis_height_px == 500
    assert result.original_width_px == 2000
    assert result.original_height_px == 1000
    assert result.analysis_pixel_count == (
        result.analysis_width_px * result.analysis_height_px
    )


def test_original_dimensions_recorded_before_resize(
    analyzer: ImageQualityAnalyzer,
) -> None:
    image = Image.fromarray(np.zeros((2000, 3000), dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.original_width_px == 3000
    assert result.original_height_px == 2000
    assert result.original_pixel_count == 3000 * 2000


def test_unsupported_input_handled(analyzer: ImageQualityAnalyzer) -> None:
    result = analyzer.analyze(None)  # type: ignore[arg-type]
    assert result.status == "failed"
    assert result.errors
    assert result.original_width_px == 0
    assert result.blur_score is None


def test_empty_image_handled(analyzer: ImageQualityAnalyzer) -> None:
    image = Image.fromarray(np.zeros((0, 100), dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "failed"
    assert result.errors


# --------------------------------------------------------------------------- #
# Q3: Metrics
# --------------------------------------------------------------------------- #
def test_constant_intensity_brightness(analyzer: ImageQualityAnalyzer) -> None:
    # Uniform gray 128 -> mean == median == 128/255, contrast == 0, std == 0.
    # Foreground is unavailable on a near-uniform image (Otsu not meaningful),
    # so overall status is "partial" (Q1-Q3 metrics still computed).
    image = Image.fromarray(np.full((200, 200), 128, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "partial"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.metric_statuses["blank"] == "unavailable"
    assert abs(result.mean_brightness - 128 / 255) < 1e-6
    assert abs(result.median_brightness - 128 / 255) < 1e-6
    assert result.contrast_score == 0.0
    assert result.intensity_std == 0.0


def test_uniform_image_near_zero_blur_and_range(analyzer: ImageQualityAnalyzer) -> None:
    image = Image.fromarray(np.full((200, 200), 60, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "partial"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.blur_score < 1e-6
    assert result.contrast_score == 0.0


def test_contrast_score_in_unit_range(analyzer: ImageQualityAnalyzer) -> None:
    rng = np.random.default_rng(1)
    for _ in range(5):
        arr = rng.integers(0, 256, (100, 100), dtype=np.uint8)
        result = analyzer.analyze(Image.fromarray(arr))
        assert result.status == "success"
        assert 0.0 <= result.contrast_score <= 1.0


def test_brightness_scores_in_unit_range(analyzer: ImageQualityAnalyzer) -> None:
    rng = np.random.default_rng(2)
    for _ in range(5):
        arr = rng.integers(0, 256, (100, 100), dtype=np.uint8)
        result = analyzer.analyze(Image.fromarray(arr))
        assert result.status == "success"
        assert 0.0 <= result.mean_brightness <= 1.0
        assert 0.0 <= result.median_brightness <= 1.0


def test_blur_trend_with_gaussian_blur(analyzer: ImageQualityAnalyzer) -> None:
    # Strong synthetic blur of the same image should reduce Laplacian variance.
    base = np.zeros((400, 400), dtype=np.uint8)
    base[100:300, :] = 255  # sharp horizontal band (strong edges)
    import cv2

    sharp = Image.fromarray(base)
    mild = Image.fromarray(cv2.GaussianBlur(base, (0, 0), sigmaX=3))
    heavy = Image.fromarray(cv2.GaussianBlur(base, (0, 0), sigmaX=8))

    r_sharp = analyzer.analyze(sharp)
    r_mild = analyzer.analyze(mild)
    r_heavy = analyzer.analyze(heavy)

    assert r_sharp.status == "success"
    assert r_mild.status == "success"
    assert r_heavy.status == "success"
    assert r_sharp.blur_score is not None and r_heavy.blur_score is not None
    assert r_heavy.blur_score < r_sharp.blur_score
    assert r_mild.blur_score < r_sharp.blur_score


def test_blur_score_nonnegative(analyzer: ImageQualityAnalyzer) -> None:
    rng = np.random.default_rng(3)
    arr = rng.integers(0, 256, (100, 100), dtype=np.uint8)
    result = analyzer.analyze(Image.fromarray(arr))
    assert result.status == "success"
    assert result.blur_score is not None
    assert result.blur_score >= 0.0


def test_analysis_time_finite_and_nonnegative(analyzer: ImageQualityAnalyzer) -> None:
    image = Image.fromarray(np.zeros((100, 100), dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "partial"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.analysis_duration_ms >= 0.0
    assert result.analysis_duration_ms == result.analysis_duration_ms  # not NaN


# --------------------------------------------------------------------------- #
# Disabled metrics are skipped, not zero
# --------------------------------------------------------------------------- #
def test_disabled_metrics_are_skipped_not_zero() -> None:
    cfg = QualityConfig(enabled_metrics=["resolution"])
    analyzer = ImageQualityAnalyzer(config=cfg)
    image = Image.fromarray(np.full((100, 100), 128, dtype=np.uint8))
    result = analyzer.analyze(image)
    # Q1-Q3 metrics (except resolution) are skipped; foreground runs by default
    # but is unavailable on a near-uniform image -> overall "partial".
    assert result.status == "partial"
    assert result.metric_statuses["resolution"] == "computed"
    assert result.metric_statuses["blur"] == "skipped"
    assert result.metric_statuses["contrast"] == "skipped"
    assert result.metric_statuses["brightness"] == "skipped"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.blur_score is None
    assert result.contrast_score is None
    assert result.mean_brightness is None


# --------------------------------------------------------------------------- #
# QualityMetrics standalone (independent of the analyzer)
# --------------------------------------------------------------------------- #
def test_metrics_laplacian_variance_uniform_image() -> None:
    arr = np.full((100, 100), 100, dtype=np.uint8)
    assert QualityMetrics.laplacian_variance(arr) < 1e-6


def test_metrics_histogram_reuse_contrast_brightness() -> None:
    arr = np.tile(np.arange(256, dtype=np.uint8), (4, 1))[:100, :]
    hist, total = QualityMetrics.histogram(arr)
    assert hist.shape == (256,)
    assert total == arr.size
    contrast, std = QualityMetrics.contrast_from_histogram(
        hist, total, 1.0, 99.0
    )
    mean, median = QualityMetrics.brightness_from_histogram(hist, total)
    assert 0.0 <= contrast <= 1.0
    assert std >= 0.0
    assert 0.0 <= mean <= 1.0
    assert 0.0 <= median <= 1.0


def test_metrics_rejects_non_grayscale() -> None:
    with pytest.raises(ValueError):
        QualityMetrics.laplacian_variance(np.zeros((10, 10, 3), dtype=np.uint8))
    with pytest.raises(ValueError):
        QualityMetrics.histogram(np.zeros((10, 10, 3), dtype=np.uint8))


# --------------------------------------------------------------------------- #
# Q4: Foreground density and blank-page assessment
# --------------------------------------------------------------------------- #
def test_foreground_white_image(analyzer: ImageQualityAnalyzer) -> None:
    """Fully white image: foreground unavailable (Otsu not meaningful)."""
    image = Image.fromarray(np.full((200, 200), 255, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "partial"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.metric_statuses["blank"] == "unavailable"
    assert result.foreground_ratio is None
    assert result.foreground_threshold is None
    assert result.blank_status is None


def test_foreground_dark_image(analyzer: ImageQualityAnalyzer) -> None:
    """Fully dark image: foreground unavailable (Otsu not meaningful, std=0)."""
    image = Image.fromarray(np.full((200, 200), 30, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status == "partial"
    assert result.metric_statuses["foreground"] == "unavailable"
    assert result.metric_statuses["blank"] == "unavailable"
    assert result.foreground_ratio is None
    assert result.foreground_threshold is None
    assert result.blank_status is None


def test_foreground_handwritten_line(analyzer: ImageQualityAnalyzer) -> None:
    """White page with a dark handwritten-style line: measurable foreground."""
    arr = np.full((200, 400), 255, dtype=np.uint8)
    arr[90:110, 50:350] = 50  # thick dark "line"
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["foreground"] == "computed"
    assert result.foreground_ratio is not None
    assert result.foreground_ratio > 0.01  # detectable content
    assert result.blank_status == "likely_non_blank"


def test_foreground_small_equation(analyzer: ImageQualityAnalyzer) -> None:
    """Small mathematical symbol on white page: not misclassified as blank."""
    arr = np.full((200, 200), 255, dtype=np.uint8)
    # Small isolated dark cluster (e.g. a minus sign or small symbol)
    arr[95:105, 95:105] = 40
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.blank_status in ("likely_non_blank", "uncertain")
    # Must NOT be likely_blank (conservative: sparse content is not blank)
    assert result.blank_status != "likely_blank"


def test_foreground_low_contrast_strokes(analyzer: ImageQualityAnalyzer) -> None:
    """Thin, low-contrast strokes: foreground detectable but low contrast."""
    arr = np.full((200, 200), 240, dtype=np.uint8)
    arr[90:110, :] = 200  # faint gray line
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["foreground"] == "computed"
    assert result.foreground_ratio is not None
    assert result.contrast_score is not None
    assert result.contrast_score < 0.3  # low contrast


def test_foreground_ruled_page(analyzer: ImageQualityAnalyzer) -> None:
    """Ruled but otherwise empty notebook page: lines are foreground, not blank."""
    arr = np.full((200, 200), 255, dtype=np.uint8)
    for y in range(20, 200, 20):
        arr[y, :] = 100  # ruled lines
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["foreground"] == "computed"
    assert result.foreground_ratio is not None
    assert result.foreground_ratio > 0.0  # lines detected as foreground
    assert result.blank_status != "likely_blank"  # ruled = content


def test_foreground_blank_with_shadow(analyzer: ImageQualityAnalyzer) -> None:
    """Blank page with synthetic shadow: illumination detects variation."""
    arr = np.full((200, 200), 240, dtype=np.uint8)
    arr[100:, 100:] = 100  # shadow on bottom-right quadrant (full tiles)
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None
    assert result.illumination_score > 0.1  # shadow detected
    assert result.blank_status != "likely_blank"  # shadow is not blank


def test_foreground_noisy_blank(analyzer: ImageQualityAnalyzer) -> None:
    """Noisy blank page: noise may raise foreground but blank still conservative."""
    rng = np.random.default_rng(7)
    arr = rng.integers(230, 256, (200, 200), dtype=np.uint8)
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status in ("success", "partial")
    assert result.metric_statuses["foreground"] == "computed"
    # Noisy blank must not be confidently likely_blank (safety property).
    assert result.blank_status != "likely_blank"


def test_foreground_dense_diagram(analyzer: ImageQualityAnalyzer) -> None:
    """Dense writing or diagram: high foreground, likely_non_blank."""
    arr = np.zeros((200, 200), dtype=np.uint8)
    arr[40:160, 40:160] = 255  # white page with dark border + content
    arr[60:140, 60:140] = 50   # dense dark region
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["foreground"] == "computed"
    assert result.foreground_ratio is not None
    assert result.foreground_ratio > 0.1
    assert result.blank_status == "likely_non_blank"


def test_foreground_disabled(analyzer: ImageQualityAnalyzer) -> None:
    """Foreground disabled: metric is skipped, blank is unavailable."""
    cfg = QualityConfig(foreground_enabled=False, blank_assessment_enabled=True)
    analyzer_disabled = ImageQualityAnalyzer(config=cfg)
    arr = np.full((200, 200), 128, dtype=np.uint8)
    image = Image.fromarray(arr)
    result = analyzer_disabled.analyze(image)
    assert result.metric_statuses["foreground"] == "skipped"
    assert result.metric_statuses["blank"] == "unavailable"
    assert result.foreground_ratio is None
    assert result.blank_status is None


def test_foreground_threshold_override(analyzer: ImageQualityAnalyzer) -> None:
    """Calibrated foreground threshold override is used and reported."""
    cfg = QualityConfig(foreground_threshold=100)
    analyzer_override = ImageQualityAnalyzer(config=cfg)
    arr = np.full((100, 100), 150, dtype=np.uint8)
    arr[40:60, 40:60] = 50  # small dark region
    image = Image.fromarray(arr)
    result = analyzer_override.analyze(image)
    assert result.status == "success"
    assert result.foreground_threshold == 100
    assert result.foreground_ratio is not None


# --------------------------------------------------------------------------- #
# Q5: Regional illumination assessment
# --------------------------------------------------------------------------- #
def test_illumination_uniform_bright(analyzer: ImageQualityAnalyzer) -> None:
    """Uniform bright background: very low illumination variation."""
    image = Image.fromarray(np.full((200, 200), 240, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status in ("success", "partial")
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None
    assert result.illumination_score < 0.05


def test_illumination_uniform_dark(analyzer: ImageQualityAnalyzer) -> None:
    """Uniform dark background: low spatial variation (not good exposure)."""
    image = Image.fromarray(np.full((200, 200), 40, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.status in ("success", "partial")
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None
    assert result.illumination_score < 0.05


def test_illumination_gradient(analyzer: ImageQualityAnalyzer) -> None:
    """Horizontal brightness gradient: illumination score increases."""
    arr = np.tile(np.linspace(0, 255, 200, dtype=np.uint8), (200, 1))
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None
    assert result.illumination_score > 0.5  # strong gradient


def test_illumination_localized_shadow(analyzer: ImageQualityAnalyzer) -> None:
    """Localized artificial shadow: detectable illumination variation."""
    arr = np.full((200, 200), 240, dtype=np.uint8)
    arr[100:, 100:] = 80  # dark shadow on bottom-right quadrant (full tiles)
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None
    assert result.illumination_score > 0.1


def test_illumination_dense_drawing(analyzer: ImageQualityAnalyzer) -> None:
    """Dense dark drawings on well-lit paper: possible false positive."""
    arr = np.full((200, 200), 240, dtype=np.uint8)
    arr[30:170, 30:170] = 60  # large dark drawing
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.status == "success"
    assert result.metric_statuses["illumination"] == "computed"
    assert result.illumination_score is not None


def test_illumination_tiny_image(analyzer: ImageQualityAnalyzer) -> None:
    """Tiny image: illumination unavailable (grid can't form)."""
    image = Image.fromarray(np.full((3, 3), 200, dtype=np.uint8))
    result = analyzer.analyze(image)
    assert result.metric_statuses["illumination"] == "unavailable"
    assert result.illumination_score is None


def test_illumination_disabled(analyzer: ImageQualityAnalyzer) -> None:
    """Illumination disabled: metric is skipped."""
    cfg = QualityConfig(illumination_enabled=False)
    analyzer_disabled = ImageQualityAnalyzer(config=cfg)
    image = Image.fromarray(np.full((100, 100), 200, dtype=np.uint8))
    result = analyzer_disabled.analyze(image)
    assert result.metric_statuses["illumination"] == "skipped"
    assert result.illumination_score is None


# --------------------------------------------------------------------------- #
# Q4/Q5: Blank status conservative behavior
# --------------------------------------------------------------------------- #
def test_blank_status_conservative_sparse_content(
    analyzer: ImageQualityAnalyzer,
) -> None:
    """Sparse content must not be misclassified as likely_blank."""
    arr = np.full((200, 200), 255, dtype=np.uint8)
    arr[90:110, 90:110] = 40  # tiny dark spot (small equation fragment)
    image = Image.fromarray(arr)
    result = analyzer.analyze(image)
    assert result.blank_status in ("likely_non_blank", "uncertain")
    assert result.blank_status != "likely_blank"


def test_blank_status_unavailable_when_foreground_disabled() -> None:
    """Blank assessment unavailable when foreground is disabled."""
    cfg = QualityConfig(foreground_enabled=False, blank_assessment_enabled=True)
    analyzer_disabled = ImageQualityAnalyzer(config=cfg)
    image = Image.fromarray(np.full((100, 100), 200, dtype=np.uint8))
    result = analyzer_disabled.analyze(image)
    assert result.metric_statuses["blank"] == "unavailable"
    assert result.blank_status is None

