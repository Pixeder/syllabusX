"""Preliminary Q1-Q3 quality analyzer benchmark.

Renders pages of tests/sample.pdf through the existing PdfRenderer at 200 DPI,
decodes each artifact with Pillow, runs ImageQualityAnalyzer, and records
actual latency and resource measurements. Results are printed to stdout and
appended to benchmarks/image_quality_benchmark.md.

No new service, queue, GPU dependency, or model is introduced.
"""

from __future__ import annotations

import shutil
import statistics
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from document_processing.quality_analysis import ImageQualityAnalyzer
from document_processing.rendering import PdfRenderer, RenderConfig

SAMPLE_PDF = Path(__file__).resolve().parent.parent / "tests" / "sample.pdf"


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    return float(np.percentile(np.asarray(values, dtype=np.float64), pct))


def main() -> None:
    config = RenderConfig(dpi=200, image_format="PNG", color_mode="RGB")
    tmp_dir = Path(tempfile.mkdtemp(prefix="qa_benchmark_"))
    config.output_destination = tmp_dir

    analyzer = ImageQualityAnalyzer()

    analysis_times: list[float] = []
    decode_times: list[float] = []
    per_metric: dict[str, list[float]] = {"blur": [], "contrast": [], "brightness": []}
    pages = 0
    failures = 0
    partials = 0

    try:
        with PdfRenderer(SAMPLE_PDF, config=config) as renderer:
            results = renderer.render_document()
        for result in results:
            if result.status != "success" or not result.output_path:
                failures += 1
                continue
            pages += 1
            # Decode the rendered artifact (decode time excluded from analysis).
            decode_start = time.perf_counter()
            try:
                image = Image.open(result.output_path)
                image.load()
            except Exception:
                failures += 1
                continue
            decode_times.append((time.perf_counter() - decode_start) * 1000.0)

            qa_result = analyzer.analyze(
                image, page_number=result.page_number,
                effective_render_dpi=result.dpi,
            )
            image.close()

            if qa_result.status == "failed":
                failures += 1
            elif qa_result.status == "partial":
                partials += 1

            analysis_times.append(qa_result.analysis_duration_ms)
            for name in ("blur", "contrast", "brightness"):
                timing = qa_result.metric_timings_ms.get(name)
                if timing is not None:
                    per_metric[name].append(timing)

        print("=== Image Quality Analyzer Benchmark (Q1-Q3) ===")
        print(f"Source: {SAMPLE_PDF.name}")
        print(f"Pages rendered: {pages}, failures: {failures}, partials: {partials}")
        print(f"Config: max_analysis_long_edge=1000, metrics=resolution,blur,contrast,brightness")
        print()
        if analysis_times:
            print("Analysis latency (ms, prep + compute, excludes decode):")
            print(f"  mean   = {statistics.mean(analysis_times):.3f}")
            print(f"  p50    = {percentile(analysis_times, 50):.3f}")
            print(f"  p95    = {percentile(analysis_times, 95):.3f}")
            print(f"  min    = {min(analysis_times):.3f}")
            print(f"  max    = {max(analysis_times):.3f}")
            total_decode = sum(decode_times)
            print(f"  decode mean = {statistics.mean(decode_times):.3f} ms (n={len(decode_times)})")
            print(f"  throughput  = {pages / (sum(analysis_times) / 1000.0):.2f} pages/sec (analysis only)")
            print()
            print("Per-metric timing (ms, mean over pages):")
            for name in ("blur", "contrast", "brightness"):
                vals = per_metric[name]
                if vals:
                    print(f"  {name:9s}: mean={statistics.mean(vals):.3f} "
                          f"p50={percentile(vals, 50):.3f} p95={percentile(vals, 95):.3f}")
        else:
            print("No successful page analyses to report.")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
