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
