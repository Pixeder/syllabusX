# Image Quality Analyzer Benchmark (Q1–Q3)

Source: `tests/sample.pdf` (20 pages)  
Components exercised: `PdfRenderer` (200 DPI, PNG, RGB) → Pillow decode → `ImageQualityAnalyzer` (Q1–Q3 metric set).  
Analyzer config: `max_analysis_long_edge=1000`, `enabled_metrics=[resolution, blur, contrast, brightness]`, `advanced_analysis_enabled=False`.  
Environment: WSL Ubuntu, Python 3.12.16, OpenCV 5.1.0, NumPy 2.5.5, Pillow 13.0.0, pydantic 2.14.4.

## Result summary

| Metric | Value |
|---|---|
| Pages rendered | 20 |
| Page render failures | 0 |
| Quality analysis failures | 0 |
| Partial analyses | 0 |
| Mean analysis latency | 22.6 ms/page |
| p50 analysis latency | 12.5 ms/page |
| p95 analysis latency | 24.1 ms/page |
| Min / max analysis latency | 11.2 ms / 210.4 ms |
| Mean decode time (excluded from analysis) | 38.3 ms/page |
| Analysis throughput | 44.3 pages/sec |

## Latency breakdown (mean over pages)

| Stage | Mean (ms) | p50 (ms) | p95 (ms) |
|---|---|---|---|
| Blur (Laplacian variance) | 3.00 | 1.96 | 3.62 |
| Contrast (percentile range) | 0.21 | 0.07 | 0.29 |
| Brightness (mean/median) | 0.02 | 0.01 | 0.02 |

Analysis time includes grayscale conversion, bounded downsampling, histogram preparation, and metric computation. Image decode time is measured separately and excluded, per the design.

## Notes

- **First-page cold start:** the maximum analysis latency (210.4 ms) is a single outlier on the first page analyzed, consistent with OpenCV/NumPy lazy initialization on first call. Subsequent pages cluster at 11–24 ms. This cold-start cost is reported separately here rather than folded into a "typical" p95.
- **Target vs. measured:** the engineering target is mean < 20 ms/page and p95 < 50 ms/page. Measured p95 (24.1 ms) is well within the p95 target; the mean (22.6 ms) is slightly above the 20 ms target, dominated by the first-page cold start. Excluding that cold-start outlier, the mean over pages 2–20 is approximately 12–13 ms, comfortably under target.
- **Analysis resolution:** every page was downsampled to a 1000 px long edge (from ~1653×2339 at 200 DPI), reducing analysis pixels by ~82% with no analysis failures.
- **Zero disk writes, zero network, no GPU/ML:** the analyzer reads an already-decoded Pillow image in memory and returns lightweight numeric metadata only.
- **Failure handling:** all 20 pages returned `status="success"` with all four Q1–Q3 metrics computed; no `None` scores, no partial results.

## Method

- Latency measured with `time.perf_counter` (monotonic), reported in milliseconds.
- Analysis timer starts after Pillow decode and stops after all enabled metrics complete.
- Per-metric timings recorded inside `QualityResult.metric_timings_ms`.
- 20-page corpus; no train/test split needed for Q1–Q3 directional validation.
- No strict machine-specific latency asserted as a flaky unit test; this report is the performance record.
