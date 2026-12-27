"""Independent numerical quality metrics on prepared grayscale arrays.

This module keeps computation separate from orchestration so individual
metrics can be unit tested without loading a PDF or an image file. All
operations are vectorized (OpenCV/NumPy) — there are no Python
pixel-by-pixel loops.

The shared 256-bin grayscale histogram is computed once and reused for
contrast and brightness, per the analyzer design.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

# Fixed Laplacian kernel size, kept consistent across benchmarks.
LAPLACIAN_KSIZE = 3

# Number of bins in the shared grayscale histogram.
HISTOGRAM_BINS = 256
MAX_INTENSITY = 255


class QualityMetrics:
    """Numerical quality operations on 8-bit grayscale arrays.

    Methods are static so they can be called directly in unit tests without
    constructing an analyzer. None of the methods mutate their input array.
    """

    # ------------------------------------------------------------------ #
    # Blur
    # ------------------------------------------------------------------ #
    @staticmethod
    def laplacian_variance(gray: np.ndarray, ksize: int = LAPLACIAN_KSIZE) -> float:
        """Return the variance of the Laplacian response of *gray*.

        A signed/floating-point output format (CV_64F) preserves negative
        Laplacian responses. The returned variance is nonnegative. Higher
        variance generally indicates stronger high-frequency transitions
        (sharper edges); lower variance can indicate blur, noise, sparse
        content, or downsampling. It is not a calibrated probability of blur.
        """
        if gray.ndim != 2:
            raise ValueError(
                f"Expected a 2-D grayscale array, got {gray.ndim} dimensions."
            )
        if gray.size == 0:
            raise ValueError("Cannot compute blur on an empty array.")
        laplacian = cv2.Laplacian(gray, cv2.CV_64F, ksize=ksize)
        return float(np.var(laplacian))

    # ------------------------------------------------------------------ #
    # Shared histogram
    # ------------------------------------------------------------------ #
    @staticmethod
    def histogram(gray: np.ndarray) -> tuple[np.ndarray, int]:
        """Return the 256-bin intensity histogram and total pixel count.

        The histogram is reused by contrast and brightness so the image is
        scanned only once for both metrics.
        """
        if gray.ndim != 2:
            raise ValueError(
                f"Expected a 2-D grayscale array, got {gray.ndim} dimensions."
            )
        if gray.size == 0:
            raise ValueError("Cannot build a histogram of an empty array.")
        hist = cv2.calcHist([gray], [0], None, [HISTOGRAM_BINS], [0, MAX_INTENSITY + 1])
        hist = hist.astype(np.float64).flatten()
        total = int(hist.sum())
        return hist, total

    @staticmethod
    def _percentile_from_histogram(
        hist: np.ndarray, total: int, percentile: float
    ) -> float:
        """Return the intensity value at *percentile* from a 256-bin histogram.

        Uses a cumulative-distribution lookup: the smallest intensity whose
        cumulative count reaches the given percentile fraction.
        """
        if total <= 0:
            return 0.0
        cdf = np.cumsum(hist)
        cdf /= cdf[-1]
        target = min(max(percentile / 100.0, 0.0), 1.0)
        idx = int(np.searchsorted(cdf, target, side="left"))
        return float(min(max(idx, 0), HISTOGRAM_BINS - 1))

    @staticmethod
    def _histogram_mean_std(
        hist: np.ndarray, total: int
    ) -> tuple[float, float]:
        """Return mean and standard deviation of intensity from a histogram."""
        if total <= 0:
            return 0.0, 0.0
        bins = np.arange(HISTOGRAM_BINS, dtype=np.float64)
        mean = float(np.sum(bins * hist) / total)
        variance = float(np.sum((bins - mean) ** 2 * hist) / total)
        variance = max(variance, 0.0)
        return mean, math.sqrt(variance)

    # ------------------------------------------------------------------ #
    # Contrast
    # ------------------------------------------------------------------ #
    @staticmethod
    def contrast_from_histogram(
        hist: np.ndarray, total: int, low_percentile: float, high_percentile: float
    ) -> tuple[float, float]:
        """Return ``(contrast_score, intensity_std)`` from a shared histogram.

        ``contrast_score = (P_high - P_low) / 255`` clamped to ``[0, 1]``.
        ``intensity_std`` is the grayscale intensity standard deviation in
        pixel units.
        """
        p_low = QualityMetrics._percentile_from_histogram(
            hist, total, low_percentile
        )
        p_high = QualityMetrics._percentile_from_histogram(
            hist, total, high_percentile
        )
        contrast = (p_high - p_low) / MAX_INTENSITY
        contrast = min(max(contrast, 0.0), 1.0)
        _, std = QualityMetrics._histogram_mean_std(hist, total)
        return float(contrast), float(std)

    # ------------------------------------------------------------------ #
    # Brightness
    # ------------------------------------------------------------------ #
    @staticmethod
    def brightness_from_histogram(
        hist: np.ndarray, total: int
    ) -> tuple[float, float]:
        """Return ``(mean_brightness, median_brightness)`` in ``[0, 1]``.

        Both values are derived from the same histogram used for contrast.
        """
        mean, _ = QualityMetrics._histogram_mean_std(hist, total)
        median = QualityMetrics._percentile_from_histogram(hist, total, 50.0)
        return float(mean / MAX_INTENSITY), float(median / MAX_INTENSITY)

    # ------------------------------------------------------------------ #
    # Q4: Foreground density (Otsu thresholding)
    # ------------------------------------------------------------------ #
    @staticmethod
    def otsu_foreground_ratio(
        gray: np.ndarray,
        threshold: int | None = None,
        polarity: str = "dark_on_light",
    ) -> tuple[float | None, int | None]:
        """Estimate foreground ratio using Otsu thresholding.

        Pixels at or below the threshold are treated as candidate dark
        foreground for the default ``"dark_on_light"`` polarity; for
        ``"light_on_dark"`` the polarity is inverted.

        Returns ``(foreground_ratio, threshold_used)``. ``foreground_ratio`` is
        ``None`` when Otsu is not meaningful (near-uniform image) and no
        forced threshold is provided. The returned ratio is always in
        ``[0, 1]``.

        Does not mutate *gray*.
        """
        if gray.ndim != 2:
            raise ValueError(
                f"Expected a 2-D grayscale array, got {gray.ndim} dimensions."
            )
        if gray.size == 0:
            raise ValueError("Cannot compute foreground on an empty array.")
        if polarity not in ("dark_on_light", "light_on_dark"):
            raise ValueError(
                f"Invalid polarity '{polarity}'. "
                "Allowed: 'dark_on_light', 'light_on_dark'."
            )

        # Near-uniform image: Otsu split is not meaningful without a forced
        # threshold. Use intensity standard deviation as a cheap guard.
        intensity_std = float(np.std(gray))
        if intensity_std < 1.0 and threshold is None:
            return None, None

        if threshold is None:
            otsu_threshold, _ = cv2.threshold(
                gray, 0, MAX_INTENSITY,
                cv2.THRESH_BINARY + cv2.THRESH_OTSU,
            )
            threshold = int(otsu_threshold)

        threshold = max(0, min(MAX_INTENSITY, threshold))

        if polarity == "dark_on_light":
            mask = gray <= threshold
        else:
            mask = gray >= threshold

        foreground_ratio = float(mask.sum()) / float(gray.size)
        foreground_ratio = min(max(foreground_ratio, 0.0), 1.0)

        return foreground_ratio, threshold

    # ------------------------------------------------------------------ #
    # Q5: Regional illumination
    # ------------------------------------------------------------------ #
    @staticmethod
    def illumination_score(
        gray: np.ndarray,
        grid_rows: int = 4,
        grid_cols: int = 4,
        background_percentile: float = 90.0,
    ) -> float | None:
        """Estimate regional illumination variation.

        Splits *gray* into a ``grid_rows`` x ``grid_cols`` grid and estimates
        the local background brightness of each tile using the given intensity
        percentile (default P90, suitable for the light-paper assumption).
        Returns ``(max_tile_bg - min_tile_bg) / 255`` normalized to ``[0, 1]``,
        or ``None`` when the grid cannot be formed (image too small or fewer
        than two non-empty tiles).

        A higher score indicates stronger spatial brightness variation, which
        may indicate shadows or uneven lighting. Dense writing, dark diagrams,
        borders, or intentionally shaded regions can produce false positives.

        Does not mutate *gray*.
        """
        if gray.ndim != 2:
            raise ValueError(
                f"Expected a 2-D grayscale array, got {gray.ndim} dimensions."
            )
        if gray.size == 0:
            raise ValueError("Cannot compute illumination on an empty array.")
        if grid_rows < 1 or grid_cols < 1:
            raise ValueError(
                f"Grid dimensions must be positive, got {grid_rows}x{grid_cols}."
            )
        if not 0.0 <= background_percentile <= 100.0:
            raise ValueError(
                f"background_percentile must be in [0, 100], "
                f"got {background_percentile}."
            )

        height, width = gray.shape
        if height < grid_rows or width < grid_cols:
            return None

        tile_backgrounds: list[float] = []
        for r in range(grid_rows):
            y0 = (r * height) // grid_rows
            y1 = ((r + 1) * height) // grid_rows
            for c in range(grid_cols):
                x0 = (c * width) // grid_cols
                x1 = ((c + 1) * width) // grid_cols
                if y1 <= y0 or x1 <= x0:
                    continue
                tile = gray[y0:y1, x0:x1]
                if tile.size == 0:
                    continue
                bg = float(np.percentile(tile, background_percentile))
                tile_backgrounds.append(bg)

        if len(tile_backgrounds) < 2:
            return None

        score = (max(tile_backgrounds) - min(tile_backgrounds)) / MAX_INTENSITY
        return float(min(max(score, 0.0), 1.0))
