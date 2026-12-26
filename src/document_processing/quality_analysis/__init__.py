"""Image quality analysis module for the document_processing package.

Public API:
    QualityConfig          - validated, serializable analysis settings.
    QualityResult          - typed, lightweight quality measurements.
    QualityMetrics         - independent numerical operations on grayscale arrays.
    ImageQualityAnalyzer   - validates input, prepares a bounded grayscale
                             analysis image, orchestrates metrics, and returns
                             a QualityResult.
"""

from .analyzer import ImageQualityAnalyzer
from .config import QualityConfig
from .metrics import QualityMetrics
from .result import QualityResult

__all__ = [
    "ImageQualityAnalyzer",
    "QualityConfig",
    "QualityMetrics",
    "QualityResult",
]
