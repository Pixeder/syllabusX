"""Image quality analyzer orchestration.

The :class:`ImageQualityAnalyzer` accepts an already-decoded image, prepares a
bounded grayscale analysis representation once, runs the enabled quality
metrics, records timings, and returns a lightweight :class:`QualityResult`.

It does not decode images itself, does not write to disk, does not call any
OCR/VLM/model, and does not mutate the caller's image. The original pixels
remain available to the caller for OCR and preprocessing.
"""

from __future__ import annotations

import time
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .config import QualityConfig
from .metrics import QualityMetrics
from .result import QualityResult


class ImageQualityAnalyzer:
    """Synchronous, CPU-only image quality analyzer.

    Parameters
    ----------
    config:
        Validated analysis settings. Defaults to :class:`QualityConfig` with
        its built-in defaults (Q1–Q3 metric set, 1000 px max long edge).
    """

    def __init__(self, config: QualityConfig | None = None) -> None:
        self.config = config or QualityConfig()

    # ------------------------------------------------------------------ #
    # Entry point
    # ------------------------------------------------------------------ #
    def analyze(
        self,
        image: Image.Image,
        *,
        page_id: str | None = None,
        page_number: int | None = None,
        effective_render_dpi: int | None = None,
    ) -> QualityResult:
        """Analyze *image* and return a :class:`QualityResult`.

        The caller owns *image*; it is neither closed nor mutated. Decoding
        time is excluded from :attr:`QualityResult.analysis_duration_ms`.
        Invalid or empty input produces a ``failed`` result rather than
        raising, so callers can continue processing other pages.

        All Q1–Q5 metrics appear in ``metric_statuses``: enabled metrics are
        ``"computed"``/``"failed"``/``"unavailable"``, disabled ones are
        ``"skipped"``. Resolution is always ``"computed"`` (it is just image
        dimensions).
        """
        total_start = time.perf_counter()
        errors: list[str] = []
        warnings: list[str] = []
        metric_timings: dict[str, float] = {}
        quality_flags: list[str] = []

        # Default statuses: everything skipped until computed.
        metric_statuses = {
            "resolution": "computed",
            "blur": "skipped",
            "contrast": "skipped",
            "brightness": "skipped",
            "foreground": "skipped",
            "illumination": "skipped",
            "blank": "skipped",
        }

        # ------------------------------------------------------------------
        # 1. Validate input and record original dimensions.
        # ------------------------------------------------------------------
        prep_start = time.perf_counter()
        prep_errors: list[str] = []
        analysis: np.ndarray | None = None
        original_width = 0
        original_height = 0
        original_pixel_count = 0

        try:
            original_width, original_height = self._validate_input(image)
            original_pixel_count = original_width * original_height
        except (TypeError, ValueError) as exc:
            prep_errors.append(str(exc))
            original_width = original_height = original_pixel_count = 0

        # ------------------------------------------------------------------
        # 2. Prepare bounded grayscale analysis image (if input was valid).
        # ------------------------------------------------------------------
        if not prep_errors:
            try:
                analysis, prep_warnings_local = self._prepare_analysis_image(
                    image, self.config.max_analysis_long_edge
                )
                warnings.extend(prep_warnings_local)
            except (TypeError, ValueError) as exc:
                prep_errors.append(str(exc))

        errors.extend(prep_errors)
        metric_timings["preparation"] = (time.perf_counter() - prep_start) * 1000.0

        # Analysis dimensions (zero when preparation failed).
        analysis_width = 0
        analysis_height = 0
        analysis_pixel_count = 0
        if analysis is not None:
            analysis_height, analysis_width = analysis.shape
            analysis_pixel_count = analysis_width * analysis_height

        # If preparation fatally failed, return a failed result immediately.
        if prep_errors:
            return QualityResult(
                page_id=page_id,
                page_number=page_number,
                original_width_px=original_width,
                original_height_px=original_height,
                original_pixel_count=original_pixel_count,
                analysis_width_px=analysis_width,
                analysis_height_px=analysis_height,
                analysis_pixel_count=analysis_pixel_count,
                effective_render_dpi=effective_render_dpi,
                metric_statuses=metric_statuses,
                analysis_duration_ms=(time.perf_counter() - total_start) * 1000.0,
                metric_timings_ms=metric_timings,
                config_version=self.config.config_version,
                status="failed",
                errors=errors,
                warnings=warnings,
            )

        # ------------------------------------------------------------------
        # 3. Shared histogram (computed once, reused by contrast & brightness).
        # ------------------------------------------------------------------
        hist: np.ndarray | None = None
        hist_total = 0
        if "contrast" in self.config.enabled_metrics or \
           "brightness" in self.config.enabled_metrics:
            hist_start = time.perf_counter()
            try:
                hist, hist_total = QualityMetrics.histogram(analysis)
            except (TypeError, ValueError) as exc:
                errors.append(f"histogram: {exc}")
            metric_timings["histogram"] = (time.perf_counter() - hist_start) * 1000.0

        # ------------------------------------------------------------------
        # 4. Run enabled Q1–Q3 metrics.
        # ------------------------------------------------------------------
        blur_score: float | None = None
        contrast_score: float | None = None
        intensity_std: float | None = None
        mean_brightness: float | None = None
        median_brightness: float | None = None

        if "blur" in self.config.enabled_metrics:
            status, blur_score = self._run_blur(analysis, metric_timings, errors)
            metric_statuses["blur"] = status
            self._add_blur_flags(blur_score, quality_flags)
        if "contrast" in self.config.enabled_metrics:
            status, contrast_score, intensity_std = self._run_contrast(
                hist, hist_total, self.config, metric_timings, errors
            )
            metric_statuses["contrast"] = status
            self._add_contrast_flags(contrast_score, quality_flags)
        if "brightness" in self.config.enabled_metrics:
            status, mean_brightness, median_brightness = self._run_brightness(
                hist, hist_total, metric_timings, errors
            )
            metric_statuses["brightness"] = status
            self._add_brightness_flags(mean_brightness, quality_flags)

        # ------------------------------------------------------------------
        # 5. Run Q4 foreground density (if enabled).
        # ------------------------------------------------------------------
        foreground_ratio: float | None = None
        foreground_threshold: int | None = None
        if self.config.foreground_enabled:
            status, foreground_ratio, foreground_threshold = self._run_foreground(
                analysis, self.config, metric_timings, errors, warnings
            )
            metric_statuses["foreground"] = status

        # ------------------------------------------------------------------
        # 6. Run Q5 regional illumination (if enabled).
        # ------------------------------------------------------------------
        illumination_score: float | None = None
        if self.config.illumination_enabled:
            status, illumination_score = self._run_illumination(
                analysis, self.config, metric_timings, errors
            )
            metric_statuses["illumination"] = status
            self._add_illumination_flags(illumination_score, quality_flags)

        # ------------------------------------------------------------------
        # 7. Run Q4 blank-page status (if enabled and prerequisites exist).
        # ------------------------------------------------------------------
        blank_status: str | None = None
        if self.config.blank_assessment_enabled:
            blank_status = self._evaluate_blank_status(
                foreground_ratio=foreground_ratio,
                contrast_score=contrast_score,
                intensity_std=intensity_std,
                blur_score=blur_score,
                illumination_score=illumination_score,
                config=self.config,
            )
            metric_statuses["blank"] = (
                "computed" if blank_status is not None else "unavailable"
            )

        # ------------------------------------------------------------------
        # 8. Assemble result.
        # ------------------------------------------------------------------
        total_duration_ms = (time.perf_counter() - total_start) * 1000.0
        status = self._overall_status(metric_statuses, prep_errors)

        return QualityResult(
            page_id=page_id,
            page_number=page_number,
            original_width_px=original_width,
            original_height_px=original_height,
            original_pixel_count=original_pixel_count,
            analysis_width_px=analysis_width,
            analysis_height_px=analysis_height,
            analysis_pixel_count=analysis_pixel_count,
            effective_render_dpi=effective_render_dpi,
            blur_score=blur_score,
            contrast_score=contrast_score,
            intensity_std=intensity_std,
            mean_brightness=mean_brightness,
            median_brightness=median_brightness,
            foreground_ratio=foreground_ratio,
            foreground_threshold=foreground_threshold,
            blank_status=blank_status,
            illumination_score=illumination_score,
            quality_flags=quality_flags,
            metric_statuses=metric_statuses,
            analysis_duration_ms=total_duration_ms,
            metric_timings_ms=metric_timings,
            config_version=self.config.config_version,
            status=status,
            errors=errors,
            warnings=warnings,
        )

    # ------------------------------------------------------------------ #
    # Input validation / preparation
    # ------------------------------------------------------------------ #
    @staticmethod
    def _validate_input(image: Any) -> tuple[int, int]:
        """Return ``(width, height)`` for a valid non-empty Pillow image.

        Raises ``TypeError`` for non-Image input and ``ValueError`` for empty
        or unsupported images. Does not mutate *image*.
        """
        if not isinstance(image, Image.Image):
            raise TypeError(
                f"Expected a Pillow Image, got {type(image).__name__}. "
                "Pass a decoded PIL.Image.Image."
            )
        width, height = image.size
        if width <= 0 or height <= 0:
            raise ValueError(
                f"Image has zero size: {width}x{height}. "
                "Provide a non-empty decoded image."
            )
        return width, height

    @classmethod
    def _prepare_analysis_image(
        cls, image: Image.Image, max_long_edge: int
    ) -> tuple[np.ndarray, list[str]]:
        """Build an 8-bit grayscale analysis array bounded by *max_long_edge*.

        Order (stable for calibration): normalize channel order and
        composite transparency first, convert to grayscale, then downsample.
        Small images are never upscaled. Returns the analysis array plus any
        warnings. The caller's image is not closed or mutated.
        """
        warnings: list[str] = []
        gray_full = cls._to_grayscale_array(image)

        height, width = gray_full.shape
        long_edge = max(width, height)

        if long_edge > max_long_edge:
            scale = max_long_edge / float(long_edge)
            new_width = max(1, int(round(width * scale)))
            new_height = max(1, int(round(height * scale)))
            analysis = cv2.resize(
                gray_full, (new_width, new_height), interpolation=cv2.INTER_AREA
            )
            # Release the full-resolution grayscale array now that the
            # bounded analysis image exists.
            del gray_full
            if new_width != width or new_height != height:
                warnings.append(
                    f"downsampled {width}x{height} -> {new_width}x{new_height} "
                    f"(max long edge {max_long_edge})"
                )
        else:
            # Never upscale small images solely for analysis.
            analysis = gray_full

        return analysis, warnings

    @staticmethod
    def _to_grayscale_array(image: Image.Image) -> np.ndarray:
        """Convert a Pillow image to an 8-bit grayscale NumPy array.

        Pillow RGB and OpenCV BGR are not interchangeable: an RGB array is
        converted with ``COLOR_RGB2GRAY``. Transparency (RGBA) is composited
        onto a documented white background before conversion. Other modes
        (palette, binary, CMYK, …) are converted to RGB first. The input
        image is not mutated or closed.
        """
        mode = image.mode
        if mode == "L":
            pil_image = image
        elif mode == "RGBA":
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(image, mask=image.split()[3])
            pil_image = background
        elif mode == "RGB":
            pil_image = image
        else:
            pil_image = image.convert("RGB")

        array = np.asarray(pil_image)
        if array.ndim == 3:
            return cv2.cvtColor(array, cv2.COLOR_RGB2GRAY)
        return array

    # ------------------------------------------------------------------ #
    # Individual metrics (each timed; failures recorded, never misleading zeros)
    # ------------------------------------------------------------------ #
    @staticmethod
    def _run_blur(
        analysis: np.ndarray,
        metric_timings: dict[str, float],
        errors: list[str],
    ) -> tuple[str, float | None]:
        start = time.perf_counter()
        try:
            score = QualityMetrics.laplacian_variance(analysis)
            return "computed", score
        except (TypeError, ValueError) as exc:
            errors.append(f"blur: {exc}")
            return "failed", None
        finally:
            metric_timings["blur"] = (time.perf_counter() - start) * 1000.0

    @staticmethod
    def _run_contrast(
        hist: np.ndarray | None,
        hist_total: int,
        config: QualityConfig,
        metric_timings: dict[str, float],
        errors: list[str],
    ) -> tuple[str, float | None, float | None]:
        start = time.perf_counter()
        try:
            if hist is None:
                return "unavailable", None, None
            contrast, std = QualityMetrics.contrast_from_histogram(
                hist,
                hist_total,
                config.contrast_low_percentile,
                config.contrast_high_percentile,
            )
            return "computed", contrast, std
        except (TypeError, ValueError) as exc:
            errors.append(f"contrast: {exc}")
            return "failed", None, None
        finally:
            metric_timings["contrast"] = (time.perf_counter() - start) * 1000.0

    @staticmethod
    def _run_brightness(
        hist: np.ndarray | None,
        hist_total: int,
        metric_timings: dict[str, float],
        errors: list[str],
    ) -> tuple[str, float | None, float | None]:
        start = time.perf_counter()
        try:
            if hist is None:
                return "unavailable", None, None
            mean, median = QualityMetrics.brightness_from_histogram(hist, hist_total)
            return "computed", mean, median
        except (TypeError, ValueError) as exc:
            errors.append(f"brightness: {exc}")
            return "failed", None, None
        finally:
            metric_timings["brightness"] = (time.perf_counter() - start) * 1000.0

    @staticmethod
    def _run_foreground(
        analysis: np.ndarray,
        config: QualityConfig,
        metric_timings: dict[str, float],
        errors: list[str],
        warnings: list[str],
    ) -> tuple[str, float | None, int | None]:
        """Run Q4 foreground-density estimation.

        Returns ``(status, foreground_ratio, threshold_used)``.
        """
        start = time.perf_counter()
        try:
            ratio, threshold = QualityMetrics.otsu_foreground_ratio(
                analysis,
                threshold=config.foreground_threshold,
                polarity=config.foreground_polarity,
            )
            if ratio is None:
                return "unavailable", None, None
            if threshold is not None:
                warnings.append(
                    f"foreground Otsu threshold={threshold}"
                )
            return "computed", ratio, threshold
        except (TypeError, ValueError) as exc:
            errors.append(f"foreground: {exc}")
            return "failed", None, None
        finally:
            metric_timings["foreground"] = (time.perf_counter() - start) * 1000.0

    @staticmethod
    def _run_illumination(
        analysis: np.ndarray,
        config: QualityConfig,
        metric_timings: dict[str, float],
        errors: list[str],
    ) -> tuple[str, float | None]:
        """Run Q5 regional illumination estimation.

        Returns ``(status, illumination_score)``.
        """
        start = time.perf_counter()
        try:
            score = QualityMetrics.illumination_score(
                analysis,
                grid_rows=config.illumination_grid_rows,
                grid_cols=config.illumination_grid_cols,
                background_percentile=config.illumination_background_percentile,
            )
            if score is None:
                return "unavailable", None
            return "computed", score
        except (TypeError, ValueError) as exc:
            errors.append(f"illumination: {exc}")
            return "failed", None
        finally:
            metric_timings["illumination"] = (time.perf_counter() - start) * 1000.0

    # ------------------------------------------------------------------ #
    # Q4: Blank-page status
    # ------------------------------------------------------------------ #
    @staticmethod
    def _evaluate_blank_status(
        *,
        foreground_ratio: float | None,
        contrast_score: float | None,
        intensity_std: float | None,
        blur_score: float | None,
        illumination_score: float | None,
        config: QualityConfig,
    ) -> str | None:
        """Evaluate conservative blank-page tri-state.

        Returns ``"likely_blank"``, ``"likely_non_blank"``, ``"uncertain"``,
        or ``None`` when required prerequisites are unavailable.

        The rule is conservative: ``likely_blank`` requires ALL key signals
        to be weak (avoiding false blanks on sparse handwriting). Any strong
        content signal yields ``"likely_non_blank"``. Conflicting or
        insufficient evidence yields ``"uncertain"``.
        """
        # Required prerequisites: foreground, contrast, intensity std.
        if foreground_ratio is None or contrast_score is None or intensity_std is None:
            return None

        # --- likely_non_blank: any strong content signal -----------------
        has_content = (
            foreground_ratio >= config.blank_content_foreground_min
            or contrast_score >= config.blank_content_contrast_min
            or intensity_std > config.blank_intensity_std_max * 2.0
            or (blur_score is not None
                and blur_score > config.blank_blur_max * 2.0)
        )
        if has_content:
            return "likely_non_blank"

        # --- likely_blank: ALL key signals weak --------------------------
        all_weak = (
            foreground_ratio <= config.blank_foreground_ratio_max
            and contrast_score <= config.blank_contrast_max
            and intensity_std <= config.blank_intensity_std_max
            and (blur_score is None or blur_score <= config.blank_blur_max)
            and (illumination_score is None
                 or illumination_score <= config.blank_illumination_max)
        )
        if all_weak:
            return "likely_blank"

        # --- uncertain: conflicting or insufficient evidence ------------
        return "uncertain"

    # ------------------------------------------------------------------ #
    # Quality flags (observations supported by calibrated rules)
    # ------------------------------------------------------------------ #
    @classmethod
    def _add_blur_flags(
        cls, blur_score: float | None, quality_flags: list[str]
    ) -> None:
        if blur_score is not None and blur_score < 5.0:
            quality_flags.append("potential_blur")

    @classmethod
    def _add_contrast_flags(
        cls, contrast_score: float | None, quality_flags: list[str]
    ) -> None:
        if contrast_score is not None and contrast_score < 0.05:
            quality_flags.append("low_contrast")

    @classmethod
    def _add_brightness_flags(
        cls, mean_brightness: float | None, quality_flags: list[str]
    ) -> None:
        if mean_brightness is not None:
            if mean_brightness < 0.1:
                quality_flags.append("dark_background")
            elif mean_brightness > 0.95:
                quality_flags.append("overexposed")

    @classmethod
    def _add_illumination_flags(
        cls, illumination_score: float | None, quality_flags: list[str]
    ) -> None:
        if illumination_score is not None and illumination_score > 0.15:
            quality_flags.append("uneven_illumination")

    @staticmethod
    def _overall_status(
        metric_statuses: dict[str, str], prep_errors: list[str]
    ) -> str:
        enabled_computed = [
            m for m, s in metric_statuses.items() if s == "computed"
        ]
        enabled_failed = [
            m for m, s in metric_statuses.items() if s in ("failed", "unavailable")
        ]
        if prep_errors:
            return "failed"
        if not enabled_computed:
            return "failed"
        if enabled_failed:
            return "partial"
        return "success"
