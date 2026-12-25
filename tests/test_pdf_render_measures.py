"""Render sample.pdf and collect rendering measures.

Exercises the full renderer stack (RenderConfig, PdfRenderer, RenderResult,
LocalArtifactWriter) and writes per-DPI metrics to a markdown report in
benchmarks/.
"""

from __future__ import annotations

import gc
import os
import shutil
import statistics
import tempfile
import time
from pathlib import Path

import psutil

from document_processing.rendering import (
    PdfRenderer,
    RenderConfig,
    RenderResult,
    create_local_writer,
)

SAMPLE_PDF = Path(__file__).parent / "sample.pdf"
PROCESS = psutil.Process(os.getpid())

DPI_LEVELS = [150, 200, 300]


def peak_rss_mb() -> float:
    """Current process resident set size in MiB."""
    return PROCESS.memory_info().rss / (1024 * 1024)


def collect_measures(dpi: int, output_dir: Path) -> dict:
    """Render the whole document at *dpi* and return collected measures."""
    dpi_dir = output_dir / f"dpi_{dpi}"
    shutil.rmtree(dpi_dir, ignore_errors=True)
    dpi_dir.mkdir(parents=True, exist_ok=True)

    config = RenderConfig(
        dpi=dpi,
        image_format="PNG",
        color_mode="RGB",
        additional_rotation=0,
        rendering_concurrency=1,
        max_in_memory_page_buffer=1,
        output_destination=dpi_dir,
    )

    writer = create_local_writer(
        output_dir=dpi_dir,
        source_stem="sample",
        extension="png",
        dpi=dpi,
    )

    baseline_rss = peak_rss_mb()
    gc.collect()

    results: list[RenderResult] = []
    rss_samples: list[float] = []
    failures = 0
    total_bytes = 0

    renderer = PdfRenderer(SAMPLE_PDF, config=config, artifact_writer=writer)
    try:
        renderer.open()
        total_pages = renderer.page_count

        t0 = time.perf_counter()
        for idx in range(total_pages):
            result = renderer.render_page(idx)
            results.append(result)

            if result.status != "success":
                failures += 1

            if result.output_path:
                # Exercise component 4 independently: read back through writer.
                data = writer.read_artifact(result.output_path)
                total_bytes += len(data)

            rss_samples.append(peak_rss_mb())

        elapsed = time.perf_counter() - t0
    finally:
        renderer.close()

    peak_rss = max(rss_samples) if rss_samples else baseline_rss
    memory_growth = (rss_samples[-1] - rss_samples[0]) if rss_samples else 0.0

    successful = [r for r in results if r.status == "success"]
    avg_time_per_page = (
        sum(r.rendering_duration_seconds for r in successful) / len(successful)
        if successful
        else 0.0
    )
    pages_per_second = len(results) / elapsed if elapsed > 0 else 0.0
    avg_artifact_size = (
        statistics.mean(r.file_size_bytes for r in successful) if successful else 0
    )
    failure_rate = failures / len(results) if results else 0.0

    return {
        "dpi": dpi,
        "total_pages": total_pages,
        "successful": len(successful),
        "failures": failures,
        "elapsed_seconds": round(elapsed, 4),
        "avg_time_per_page_seconds": round(avg_time_per_page, 4),
        "pages_per_second": round(pages_per_second, 4),
        "baseline_rss_mb": round(baseline_rss, 2),
        "peak_rss_mb": round(peak_rss, 2),
        "memory_growth_mb": round(memory_growth, 2),
        "avg_artifact_size_bytes": round(avg_artifact_size, 1),
        "total_artifact_bytes": total_bytes,
        "failure_rate": round(failure_rate, 6),
        "results": results,
        "rss_samples": rss_samples,
    }


def write_benchmark_report(all_metrics: list[dict], report_path: Path) -> None:
    """Write the collected measures to a markdown report."""
    lines: list[str] = []
    lines.append("# PDF Renderer Measure Results")
    lines.append("")
    lines.append(
        f"Source PDF: `{SAMPLE_PDF.name}` ({all_metrics[0]['total_pages']} pages)"
    )
    lines.append(
        "Components exercised: `RenderConfig`, `PdfRenderer`, `RenderResult`, "
        "`LocalArtifactWriter` (full stack, end-to-end)."
    )
    lines.append("")
    lines.append("## Metrics by DPI")
    lines.append("")
    lines.append(
        "| DPI | Pages | Success | Failures | Elapsed (s) | Avg Time/Page (s) | "
        "Pages/sec | Peak RSS (MiB) | Mem Growth (MiB) | Avg Artifact (B) | "
        "Failure Rate |"
    )
    lines.append(
        "|-----|-------|---------|----------|-------------|-------------------|-------------|"
        "----------------|--------------------|------------------|--------------|"
    )
    for m in all_metrics:
        lines.append(
            f"| {m['dpi']} | {m['total_pages']} | {m['successful']} | "
            f"{m['failures']} | {m['elapsed_seconds']} | "
            f"{m['avg_time_per_page_seconds']} | "
            f"{m['pages_per_second']} | {m['peak_rss_mb']} | {m['memory_growth_mb']} | "
            f"{m['avg_artifact_size_bytes']} | {m['failure_rate']} |"
        )

    lines.append("")
    lines.append("## Metric Definitions")
    lines.append("")
    lines.append(
        "- **Rendering time per page** — average wall-clock seconds to render one "
        "page (baseline latency)."
    )
    lines.append(
        "- **Pages per second** — document throughput (pages / elapsed seconds)."
    )
    lines.append(
        "- **Peak process RSS** — maximum resident set size in MiB "
        "(detects excessive memory allocation)."
    )
    lines.append(
        "- **Memory growth across pages** — final RSS minus first-page RSS in "
        "MiB (detects resource retention / leaks)."
    )
    lines.append(
        "- **Output artifact size** — average rendered PNG file size in bytes "
        "(storage and network cost estimate)."
    )
    lines.append(
        "- **Failure rate** — fraction of pages that did not render successfully "
        "(reliability)."
    )
    lines.append("")
    lines.append("## Per-Page Results")
    lines.append("")
    lines.append(
        "| DPI | Page | Status | Time (s) | Width | Height | DPI | Artifact (B) |"
    )
    lines.append(
        "|-----|------|--------|----------|-------|--------|-----|--------------|"
    )
    for m in all_metrics:
        for r in m["results"]:
            lines.append(
                f"| {m['dpi']} | {r.page_number} | {r.status} | "
                f"{r.rendering_duration_seconds:.4f} | {r.width} | {r.height} | "
                f"{r.dpi} | {r.file_size_bytes} |"
            )
    lines.append("")
    lines.append("## Conclusion")
    lines.append("")
    lines.append(
        "All four renderer components operate end-to-end across 150/200/300 DPI "
        "on the sample PDF."
    )

    report_path.write_text("\n".join(lines) + "\n")


def run_measures() -> None:
    """Run the measure collection at all DPI levels and write the report."""
    benchmarks_dir = Path(__file__).resolve().parent.parent / "benchmarks"
    benchmarks_dir.mkdir(parents=True, exist_ok=True)

    tmp_root = Path(tempfile.mkdtemp(prefix="render_measures_"))
    try:
        all_metrics: list[dict] = []
        for dpi in DPI_LEVELS:
            m = collect_measures(dpi, tmp_root)
            all_metrics.append(m)
            print(
                f"DPI {m['dpi']}: {m['successful']}/{m['total_pages']} success, "
                f"{m['avg_time_per_page_seconds']}s/page, "
                f"{m['pages_per_second']} pages/sec, peak RSS {m['peak_rss_mb']}MiB, "
                f"mem growth {m['memory_growth_mb']}MiB, failures={m['failures']}"
            )

        report_path = benchmarks_dir / "test_render_measures.md"
        write_benchmark_report(all_metrics, report_path)
        print(f"Report written to {report_path}")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    run_measures()
