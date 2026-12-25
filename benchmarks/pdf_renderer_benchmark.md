# PDF Renderer Measure Results

Source PDF: `sample.pdf` (20 pages)
Components exercised: `RenderConfig`, `PdfRenderer`, `RenderResult`, `LocalArtifactWriter` (full stack, end-to-end).

## Metrics by DPI

| DPI | Pages | Success | Failures | Elapsed (s) | Avg Time/Page (s) | Pages/sec | Peak RSS (MiB) | Mem Growth (MiB) | Avg Artifact (B) | Failure Rate |
|-----|-------|---------|----------|-------------|-------------------|-------------|----------------|--------------------|------------------|--------------|
| 150 | 20 | 20 | 0 | 3.4968 | 0.1742 | 5.7195 | 40.83 | 1.03 | 905563 | 0.0 |
| 200 | 20 | 20 | 0 | 4.1564 | 0.2072 | 4.8118 | 69.23 | -12.69 | 1034996.5 | 0.0 |
| 300 | 20 | 20 | 0 | 7.0625 | 0.3516 | 2.8319 | 55.07 | -15.7 | 1478097.4 | 0.0 |

## Metric Definitions

- **Rendering time per page** — average wall-clock seconds to render one page (baseline latency).
- **Pages per second** — document throughput (pages / elapsed seconds).
- **Peak process RSS** — maximum resident set size in MiB (detects excessive memory allocation).
- **Memory growth across pages** — final RSS minus first-page RSS in MiB (detects resource retention / leaks).
- **Output artifact size** — average rendered PNG file size in bytes (storage and network cost estimate).
- **Failure rate** — fraction of pages that did not render successfully (reliability).

## Per-Page Results

| DPI | Page | Status | Time (s) | Width | Height | DPI | Artifact (B) |
|-----|------|--------|----------|-------|--------|-----|--------------|
| 150 | 1 | success | 0.2691 | 1240 | 1755 | 150 | 728191 |
| 150 | 2 | success | 0.2207 | 1240 | 1755 | 150 | 1399653 |
| 150 | 3 | success | 0.2069 | 1240 | 1755 | 150 | 1353581 |
| 150 | 4 | success | 0.1179 | 1240 | 1755 | 150 | 688636 |
| 150 | 5 | success | 0.2106 | 1240 | 1755 | 150 | 1178369 |
| 150 | 6 | success | 0.2997 | 1240 | 1755 | 150 | 1576400 |
| 150 | 7 | success | 0.1658 | 1240 | 1755 | 150 | 724212 |
| 150 | 8 | success | 0.2226 | 1240 | 1755 | 150 | 1014408 |
| 150 | 9 | success | 0.1729 | 1240 | 1755 | 150 | 865934 |
| 150 | 10 | success | 0.2202 | 1240 | 1755 | 150 | 1154020 |
| 150 | 11 | success | 0.3068 | 1240 | 1755 | 150 | 1647112 |
| 150 | 12 | success | 0.0932 | 1240 | 1755 | 150 | 381397 |
| 150 | 13 | success | 0.1519 | 1240 | 1755 | 150 | 1026464 |
| 150 | 14 | success | 0.1162 | 1240 | 1755 | 150 | 674925 |
| 150 | 15 | success | 0.1466 | 1240 | 1755 | 150 | 646837 |
| 150 | 16 | success | 0.1702 | 1240 | 1755 | 150 | 831797 |
| 150 | 17 | success | 0.0723 | 1240 | 1755 | 150 | 442469 |
| 150 | 18 | success | 0.1379 | 1240 | 1755 | 150 | 894124 |
| 150 | 19 | success | 0.1229 | 1240 | 1755 | 150 | 573530 |
| 150 | 20 | success | 0.0597 | 1240 | 1755 | 150 | 309201 |
| 200 | 1 | success | 0.2223 | 1653 | 2339 | 200 | 1037128 |
| 200 | 2 | success | 0.3442 | 1653 | 2339 | 200 | 2022710 |
| 200 | 3 | success | 0.3279 | 1653 | 2339 | 200 | 1967777 |
| 200 | 4 | success | 0.1872 | 1653 | 2339 | 200 | 1006684 |
| 200 | 5 | success | 0.3281 | 1653 | 2339 | 200 | 1683000 |
| 200 | 6 | success | 0.1169 | 1653 | 2339 | 200 | 664904 |
| 200 | 7 | success | 0.2389 | 1653 | 2339 | 200 | 1001533 |
| 200 | 8 | success | 0.3317 | 1653 | 2339 | 200 | 1435386 |
| 200 | 9 | success | 0.2631 | 1653 | 2339 | 200 | 1226977 |
| 200 | 10 | success | 0.3371 | 1653 | 2339 | 200 | 1676673 |
| 200 | 11 | success | 0.1140 | 1653 | 2339 | 200 | 671647 |
| 200 | 12 | success | 0.0720 | 1653 | 2339 | 200 | 190908 |
| 200 | 13 | success | 0.0946 | 1653 | 2339 | 200 | 430134 |
| 200 | 14 | success | 0.0718 | 1653 | 2339 | 200 | 280316 |
| 200 | 15 | success | 0.2175 | 1653 | 2339 | 200 | 904927 |
| 200 | 16 | success | 0.2583 | 1653 | 2339 | 200 | 1179026 |
| 200 | 17 | success | 0.1096 | 1653 | 2339 | 200 | 685757 |
| 200 | 18 | success | 0.2187 | 1653 | 2339 | 200 | 1357432 |
| 200 | 19 | success | 0.1909 | 1653 | 2339 | 200 | 812043 |
| 200 | 20 | success | 0.0988 | 1653 | 2339 | 200 | 464968 |
| 300 | 1 | success | 0.4254 | 2480 | 3509 | 300 | 1670331 |
| 300 | 2 | success | 0.6629 | 2480 | 3509 | 300 | 3340250 |
| 300 | 3 | success | 0.6401 | 2480 | 3509 | 300 | 3273639 |
| 300 | 4 | success | 0.3624 | 2480 | 3509 | 300 | 1668428 |
| 300 | 5 | success | 0.6120 | 2480 | 3509 | 300 | 2728711 |
| 300 | 6 | success | 0.1743 | 2480 | 3509 | 300 | 733871 |
| 300 | 7 | success | 0.4401 | 2480 | 3509 | 300 | 1533251 |
| 300 | 8 | success | 0.5754 | 2480 | 3509 | 300 | 2234462 |
| 300 | 9 | success | 0.4820 | 2480 | 3509 | 300 | 1960923 |
| 300 | 10 | success | 0.6052 | 2480 | 3509 | 300 | 2692552 |
| 300 | 11 | success | 0.1815 | 2480 | 3509 | 300 | 759054 |
| 300 | 12 | success | 0.1488 | 2480 | 3509 | 300 | 241789 |
| 300 | 13 | success | 0.1721 | 2480 | 3509 | 300 | 525397 |
| 300 | 14 | success | 0.1488 | 2480 | 3509 | 300 | 352605 |
| 300 | 15 | success | 0.1673 | 2480 | 3509 | 300 | 469077 |
| 300 | 16 | success | 0.1697 | 2480 | 3509 | 300 | 532851 |
| 300 | 17 | success | 0.2463 | 2480 | 3509 | 300 | 1231222 |
| 300 | 18 | success | 0.4283 | 2480 | 3509 | 300 | 2344515 |
| 300 | 19 | success | 0.1736 | 2480 | 3509 | 300 | 471877 |
| 300 | 20 | success | 0.2152 | 2480 | 3509 | 300 | 797142 |

## Conclusion

All four renderer components operate end-to-end across 150/200/300 DPI on the sample PDF.
