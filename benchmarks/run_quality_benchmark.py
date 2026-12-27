"""Q1-Q7 quality analyzer benchmark.

Renders pages of tests/sample.pdf through the existing PdfRenderer at 200 DPI,
decodes each artifact with Pillow, runs ImageQualityAnalyzer (Q1-Q7), and
records actual latency and resource measurements.

Compares analysis resolutions of 500, 750, 1000 and 1280 px long edge.
Reports cold (first-page) and warm (steady-state) latency separately.

No new service, queue, GPU dependency, or model is introduced.
"""

from __future__ import annotations

import shutil
import statistics
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from document_processing.quality_analysis import ImageQualityAnalyzer, QualityConfig
from document_processing.rendering import PdfRenderer, RenderConfig

SAMPLE_PDF = Path(__file__).resolve().parent.parent / "tests" / "sample.pdf"

STAGE_NAMES = [
    "preparation",
    "histogram",
    "blur",
    "contrast",
    "brightness",
    "foreground",
    "illumination",
    "blank",
]


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    return float(np.percentile(np.asarray(values, dtype=np.float64), pct))


def run_config(long_edge: int, repetitions: int = 1) -> dict:
    """Run the benchmark at a given max analysis long edge.

    Returns a dict with timing and status summaries.
    """
    all_analysis_times: list[float] = []
    all_decode_times: list[float] = []
    stage_timings: dict[str, list[float]] = {s: [] for s in STAGE_NAMES}
    per_metric: dict[str, list[float]] = {
        "blur": [], "contrast": [], "brightness": [],
        "foreground": [], "illumination": [], "blank": [],
    }
    pages = 0
    failures = 0
    partials = 0
    first_page_time: float | None = None

    config = RenderConfig(dpi=200, image_format="PNG", color_mode="RGB")
    tmp_dir = Path(tempfile.mkdtemp(prefix="qa_benchmark_"))
    config.output_destination = tmp_dir

    try:
        with PdfRenderer(SAMPLE_PDF, config=config) as renderer:
            render_results = renderer.render_document()

        for render_result in render_results:
            if render_result.status != "success" or not render_result.output_path:
                failures += 1
                continue

            # Decode (excluded from analysis timing).
            decode_start = time.perf_counter()
            try:
                image = Image.open(render_result.output_path)
                image.load()
            except Exception:
                failures += 1
                continue
            all_decode_times.append((time.perf_counter() - decode_start) * 1000.0)
            image.close()

            # Re-open for analysis (decode already measured above).
            image = Image.open(render_result.output_path)
            image.load()

            qa_config = QualityConfig(max_analysis_long_edge=long_edge)
            analyzer = ImageQualityAnalyzer(config=qa_config)

            qa_result = analyzer.analyze(
                image,
                page_number=render_result.page_number,
                effective_render_dpi=render_result.dpi,
            )
            image.close()

            if qa_result.status == "failed":
                failures += 1
            elif qa_result.status == "partial":
                partials += 1

            pages += 1
            analysis_time = qa_result.analysis_duration_ms
            all_analysis_times.append(analysis_time)
            if first_page_time is None:
                first_page_time = analysis_time

            for stage in STAGE_NAMES:
                timing = qa_result.metric_timings_ms.get(stage)
                if timing is not None:
                    stage_timings[stage].append(timing)

        # Warm = all pages except the first (cold-start) page.
        warm_times = all_analysis_times[1:] if len(all_analysis_times) > 1 else []

        return {
            "long_edge": long_edge,
            "pages": pages,
            "failures": failures,
            "partials": partials,
            "all_times": all_analysis_times,
            "warm_times": warm_times,
            "first_page_time": first_page_time,
            "decode_times": all_decode_times,
            "stage_timings": stage_timings,
            "per_metric": per_metric,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def summarize(label: str, result: dict) -> None:
    times = result["all_times"]
    warm = result["warm_times"]
    decode = result["decode_times"]
    stages = result["stage_timings"]

    print(f"\n=== Resolution: {result['long_edge']} px long edge ===")
    print(f"  Pages: {result['pages']}, failures: {result['failures']}, "
          f"partials: {result['partials']}")
    if times:
        print("  Analysis latency (ms, prep + compute, excludes decode):")
        print(f"    cold/first page = {result['first_page_time']:.3f}")
        print(f"    warm mean       = {statistics.mean(warm):.3f}" if warm
              else "    warm mean       = n/a")
        print(f"    warm p50        = {percentile(warm, 50):.3f}" if warm
              else "    warm p50        = n/a")
        print(f"    warm p95        = {percentile(warm, 95):.3f}" if warm
              else "    warm p95        = n/a")
        print(f"    all mean        = {statistics.mean(times):.3f}")
        print(f"    all p95         = {percentile(times, 95):.3f}")
        if decode:
            print(f"    decode mean     = {statistics.mean(decode):.3f} ms")
        print(
            f"    throughput      = {len(warm) / (sum(warm) / 1000.0):.2f} "
            f"pages/sec (warm, analysis only)"
        )

        print("  Stage-level timing (warm mean ms):")
        for stage in STAGE_NAMES:
            vals = stages[stage]
            if vals:
                warm_vals = vals[1:] if len(vals) > 1 else vals
                print(f"    {stage:12s}: mean={statistics.mean(warm_vals):.3f} "
                      f"p95={percentile(warm_vals, 95):.3f}")


def main() -> None:
    print("Image Quality Analyzer Benchmark (Q1-Q7)")
    print(f"Source: {SAMPLE_PDF.name}")

    for long_edge in (500, 750, 1000, 1280):
        result = run_config(long_edge)
        summarize(f"{long_edge}px", result)

    print("\nDone.")


if __name__ == "__main__":
    main()
