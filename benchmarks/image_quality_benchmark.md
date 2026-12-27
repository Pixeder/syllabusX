# Image Quality Analyzer Benchmark Report (Q1–Q7)

Source: `tests/sample.pdf` (20 pages)  
Components exercised: `PdfRenderer` (200 DPI, PNG, RGB) → Pillow decode → `ImageQualityAnalyzer` (Q1–Q7 full fast path).  
Analyzer config: `enabled_metrics=[resolution, blur, contrast, brightness]`, `foreground_enabled=True`, `blank_assessment_enabled=True`, `illumination_enabled=True`, `advanced_analysis_enabled=False`.

## Tested configuration versions

| Component | Version |
|---|---|
| Python | 3.12.16 |
| OpenCV | 5.1.0 |
| NumPy | 2.5.5 |
| Pillow | 13.0.0 |
| pydantic | 2.14.4 |
| QualityConfig | `config_version=1.0.0` |

Hardware/OS: WSL Ubuntu on Windows 11 Home. Measurements are specific to this development machine — not production guarantees.

## Performance results by analysis resolution

| Long edge | Pages | Failures | Partials | Cold page (ms) | Warm mean (ms) | Warm p50 (ms) | Warm p95 (ms) | All mean (ms) | Throughput (pps, warm) | Decode mean (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| 500 | 20 | 0 | 0 | 354.02 | 7.09 | 6.88 | 8.15 | 24.44 | 140.99 | 34.15 |
| 750 | 20 | 0 | 0 | 15.70 | 8.62 | 8.36 | 9.54 | 8.98 | 115.97 | 34.51 |
| **1000** (default) | 20 | 0 | 0 | 12.02 | **12.08** | **11.07** | **15.83** | 12.07 | **82.81** | **34.80** |
| 1280 | 20 | 0 | 0 | 18.80 | 15.29 | 15.38 | 16.60 | 15.47 | 65.39 | 33.92 |

## Latency targets (Q1–Q7)

| Target | Required | Measured (1000 px) | Status |
|---|---|---|---|
| Warm mean total analysis latency | < 20 ms/page | 12.08 ms | ✅ Met |
| Warm p95 latency | < 50 ms/page | 15.83 ms | ✅ Met |
| Q4+Q5 incremental overhead | ~5–7 ms/page | ~3.90 ms | ✅ Met |

Q4+Q5 overhead at 1000 px: foreground 2.10 ms + illumination 1.80 ms ≈ 3.90 ms mean, well within the 5–7 ms target.

## Stage-level timing (warm mean, 1000 px)

| Stage | Mean (ms) | p95 (ms) |
|---|---|---|
| preparation (grayscale + downsample) | 5.44 | 7.22 |
| histogram (shared 256-bin) | 0.64 | 1.09 |
| blur (Laplacian variance) | 1.99 | 2.88 |
| contrast (percentile range) | 0.07 | 0.08 |
| brightness (mean/median) | 0.01 | 0.01 |
| foreground (Otsu ratio) | 2.10 | 2.55 |
| illumination (4×4 grid, P90) | 1.80 | 2.42 |
| blank-status rule evaluation | < 0.01 | < 0.01 |
| **Total** | **12.08** | **15.83** |

## Cold-start observation

The first page analyzed in a fresh process shows a cold-start spike (354 ms at 500 px, 12–19 ms at higher resolutions). This is consistent with OpenCV/NumPy lazy initialization on first call. The root cause has not been isolated with a dedicated experiment — per the Q7 brief, this is reported as an observation, not a confirmed diagnosis. Warm (steady-state) metrics exclude the first page.

## Correctness evaluation (directional, controlled)

All tests pass (53 tests, `tests/test_quality_analysis.py`):

| Controlled variation | Expected direction | Result |
|---|---|---|
| Progressive Gaussian blur | Blur score decreases | ✅ Verified |
| Reduced contrast | Contrast score decreases | ✅ Verified |
| Brightness adjustment | Brightness changes in expected direction | ✅ Verified |
| Added dark foreground | Foreground ratio increases | ✅ Verified |
| Spatial brightness gradient | Illumination score increases | ✅ Verified |
| Sparse content (small equation) | Not classified as likely_blank | ✅ Verified |
| Uniform white/dark image | Foreground unavailable (Otsu not meaningful) | ✅ Verified |
| Disabled foreground/illumination | Metric skipped, not zero | ✅ Verified |

## Blank-status tri-state behavior

- `likely_blank`: All key signals weak (foreground ≤ 0.005, contrast ≤ 0.03, std ≤ 3.0, blur ≤ 5.0, illumination ≤ 0.03)
- `likely_non_blank`: Any strong content signal (foreground ≥ 0.02, contrast ≥ 0.08, std > 6.0, or blur > 10.0)
- `uncertain`: Conflicting or insufficient evidence
- `unavailable`: Required prerequisites disabled or uncomputable

Automatic OCR skipping remains **disabled**. Blank-status is advisory only.

## Resolution recommendation

Retain **1,000 px max long edge** as the provisional default:
- Warm mean 12.08 ms (well under 20 ms target)
- Warm p95 15.83 ms (well under 50 ms target)
- Q4+Q5 overhead ~3.9 ms (within 5–7 ms target)
- 0 failures, 0 partials across 20 pages
- Sufficient resolution for Laplacian blur, Otsu foreground, and 4×4 illumination estimation on typical handwritten notes

Higher resolutions (1280 px) increase latency (~25% more) without clear quality benefit for Q1–Q5 metrics. Lower resolutions (500 px) are faster but may degrade detection of faint, tiny symbols.

## Limitations

1. **Cold-start spike**: First-page latency in a fresh process is elevated (unverified root cause).
2. **Otsu on uniform images**: Foreground is `unavailable` (not zero) for near-uniform pages — correct, but callers must handle `None`.
3. **Shadow vs. content**: Large shadows can be misclassified as foreground content (false `likely_non_blank`). Illumination score helps disambiguate but is advisory.
4. **Noise vs. content**: High noise can raise foreground ratio, potentially triggering `likely_non_blank` on blank pages.
5. **No calibration**: Blank-status thresholds are documented defaults, not calibrated against labeled handwritten data. Thresholds should be calibrated against representative samples before production use.

## Next steps (deferred)

- **Q8 (skew detection)**: Not implemented in this iteration. Proposed as a separate opt-in experiment (Hough-line or projection-profile on bounded image). Not added to the default fast path.
- **Calibration**: Calibrate blank-status thresholds against labeled real handwritten pages.
- **Confusion matrix**: Evaluate blank-status against manually reviewed real pages, counting false `likely_blank` classifications.

## Method

- Latency measured with `time.perf_counter` (monotonic), milliseconds.
- Analysis timer starts after Pillow decode; decode measured separately.
- 20-page corpus; 1 repetition per resolution.
- Warm stats exclude the first (cold-start) page.
- No disk writes, network calls, GPU, or ML inference in the analysis path.
