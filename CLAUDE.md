# CLAUDE.md

This document records the work done across conversations on the SyllabusX project, with checkpoints for each session.

## Development Environment

- Claude Code runs natively on Windows using Windows Powershell.
- Python development takes place inside WSL Ubuntu.
- Project path(Ubuntu): /mnt/d/coding/SyllabusX
- Virtual environment: .venv
- Python version: 3.12.16
- Package manager: uv

## Command Execution Rules

- Execute all Python commands through wsl.exe.
- Do not use the WSL --cd argument.
- Change directories inside the Linux shell using cd.
- Always use the existing .venv/bin/python interpreter.
- Do not use python -m pip because pip is not installed.
- Use uv for dependency management.
- Do not create or modify virtual environments without approval.

## Command Examples

### Verify Python

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && .venv/bin/python --version'

### List installed packages

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && uv pip list --python .venv/bin/python'

### Run Python script

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && .venv/bin/python main.py'

### Run tests

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && .venv/bin/python -m pytest'

### Start FastAPI

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && .venv/bin/python -m uvicorn main:app --reload'

### Add dependency

wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/coding/SyllabusX && uv add PACKAGE_NAME'

---

## Project Overview

**Name:** SyllabusX  
**Purpose:** Document processing pipeline with inspection, rendering, preprocessing, and benchmarking modules.  
**Package manager:** `uv` (hatchling build backend)  
**Python:** >= 3.10

---

## Checkpoint 1 — Initial project setup (2026-12-24)

### Work completed

1. **Created `server/` folder** at `D:\coding\SyllabusX\server`.

2. **Created directory structure:**

```
src/
  document_processing/
    inspection/
    rendering/
    preprocessing/
    benchmarking/
tests/
benchmarks/
docs/
```

3. **Created `.gitignore`** — standard Python ignores (`__pycache__/`, `*.egg-info/`, `.venv/`, `.vscode/`, `.idea/`, `*.pyc`, OS files like `.DS_Store`, etc.).

4. **Created `pyproject.toml`** — project metadata, then updated with dependencies:
   - Name: `syllabusx`, version `0.1.0`
   - `requires-python = ">=3.10"`
   - Build system: `hatchling`
   - **Main dependencies:** `pypdfium2` (PDF inspection/rendering), `Pillow` (image processing/serialization), `opencv-python-headless` (image preprocessing), `numpy` (array manipulation), `pydantic` (typed processing results), `psutil` (resource measurements)
   - **Dev dependencies:** `pytest`, `ruff`
   - **Benchmark optional:** `pytest-benchmark`
   - Pytest configuration: `testpaths = ["tests"]`, coverage enabled
   - Ruff lint configuration: line-length 88, target py310

5. **Created `README.md`** — project description, structure, and uv setup instructions.

### Blocked / pending

- **`uv` installation** — the `curl | sh` install command was blocked by auto mode permissions. `uv` is not yet installed. The user needs to install `uv` manually:
  - Git Bash: `curl -LsSf https://astral.sh/uv/install.sh | sh`
  - PowerShell: `iwr -useb https://astral.sh/uv/install.ps1 | iex`
- **Virtual environment** — not yet created (pending `uv install`). Once `uv` is available:
  - `uv venv`
  - `source .venv/Scripts/activate` (Git Bash) or `.venv\Scripts\Activate.ps1` (PowerShell)
  - `uv sync` (installs main deps)
  - `uv sync --dev` (installs main + dev deps: pytest, ruff)

### Next steps

- Install `uv` manually, then run `uv venv`, activate, and `uv sync --dev` to install all dependencies.
- Add package source files under `src/document_processing/{inspection,rendering,preprocessing,benchmarking}/`.
- Add tests under `tests/`.
- Initialize git repository (`git init`) if version control is desired.

---

## Checkpoint 2 — PDF inspection module (2026-12-24)

### Work completed

1. **Built modular PDF inspection under `src/document_processing/inspection/`:**
   - `models.py` — Pydantic result models (`PdfInspectionResult`, `PageInfo`, `ImageInfo`) that are independent of pypdfium2 so results can be serialized/reused across modules.
   - `pdf_inspector.py` — `PdfInspector` class implementing:
     - `is_valid()` — whether the PDF opens without error
     - `is_encrypted()` — encryption / password-protection check
     - `get_metadata()` — document metadata (title, author, producer, dates)
     - `inspect_page(page_index)` — per-page size (points), rotation (degrees), native text presence/count, embedded images with per-image DPI
     - `inspect()` — full structured report: file size, validity, encryption, page count, metadata, per-page details, overall text/image presence, overall DPI stats
     - Context-manager support (`with PdfInspector(...) as inspector:`) and lazy document opening
   - `__init__.py` — public API exports (`PdfInspector`, `PdfInspectionResult`, `PageInfo`, `ImageInfo`)

2. **Updated `pyproject.toml`** — main dependencies now include `pypdfium2`, `Pillow`, `opencv-python-headless`, `numpy`, `pydantic`, `psutil`; dev deps `pytest`, `ruff`.

### Notes / design

- Works with pypdfium2 (`import pypdfium2 as pdfium`); defensive `getattr` fallbacks so it tolerates minor API differences across versions.
- DPI is computed per embedded image from pixel size vs. point size (1 inch = 72 points).
- Resolution/size/rotation/native-text/image presence all reported per page and aggregated across the document.
- Intended to be imported and reused by rendering/preprocessing/benchmarking modules.

### Blocked / pending

- **`uv` is installed in WSL Linux, not this Windows terminal** — install/venv creation must happen in WSL:
  - In WSL: `uv venv`, `source .venv/bin/activate`, `uv sync --dev`
- Cannot verify imports/tests run here because `uv`/pypdfium2 aren't available in this Windows shell.

### Next steps

- In WSL, install deps with `uv sync --dev`.
- Write tests under `tests/` exercising `PdfInspector` on sample PDFs.
- Add rendering/preprocessing/benchmarking modules that consume `PdfInspectionResult`.

---

## Checkpoint 3 — PDF inspection tests (2026-12-24)

### Work completed

1. **Created `tests/__init__.py`** — marks `tests/` as a Python package.

2. **Created `tests/test_pdf_inspection.py`** — test suite for `PdfInspector`:
   - `test_sample_pdf_exists` — confirms `tests/sample.pdf` is present and non-empty
   - `test_is_valid` — sample PDF opens without error
   - `test_is_readable` — result reports valid + readable (not encrypted)
   - `test_is_encrypted` — encryption flag + details are correct
   - `test_page_count` — document has at least one page
   - `test_metadata_keys` — metadata is a dict
   - `test_file_size` — reported size matches actual file size
   - `test_pages_have_numbers` — pages are 1-indexed sequentially
   - `test_pages_have_size` — each page has positive width/height in points
   - `test_pages_have_rotation` — rotation is 0/90/180/270
   - `test_native_text_detection` — per-page `has_native_text` + `text_char_count`
   - `test_image_detection` — per-page `has_images`, `image_count`, images list
   - `test_image_dpi` — per-image DPI is positive when available
   - `test_has_any_native_text` / `test_has_any_images` — aggregation matches pages
   - `test_summary_returns_string` — `summary()` includes file name
   - `test_nonexistent_pdf` — missing file yields `is_valid=False` + errors
   - `test_helpers_standalone` — `is_valid`, `is_encrypted`, `get_metadata`, `inspect_page` work individually

3. **Updated `pyproject.toml`**:
   - Removed `--cov=src` from pytest `addopts` (pytest-cov not installed)
   - Added `pythonpath = ["src"]` so tests can import `document_processing` without installing

### How to run the tests

Tests must run in **WSL** (where `uv` and `pypdfium2` are installed):

```bash
# In WSL, from the project root:
cd /mnt/d/coding/SyllabusX
source .venv/bin/activate
pytest tests/test_pdf_inspection.py -v
```

### Expected test output (to be filled in after running)

```
=================================== test session starts ===================================
platform linux -- Python 3.12.x, pytest-7.x.x, py-1.x.x, pluggy-1.x.x
rootdir: /mnt/d/coding/SyllabusX
collected 15 items

tests/test_pdf_inspection.py::test_sample_pdf_exists PASSED                         [  6%]
tests/test_pdf_inspection.py::test_is_valid PASSED                                  [ 13%]
tests/test_pdf_inspection.py::test_is_readable PASSED                               [ 20%]
tests/test_pdf_inspection.py::test_is_encrypted PASSED                              [ 27%]
tests/test_page_count PASSED                                                        [ 33%]
tests/test_metadata_keys PASSED                                                     [ 40%]
tests/test_file_size PASSED                                                         [ 47%]
tests/test_pages_have_numbers PASSED                                                [ 53%]
tests/test_pages_have_size PASSED                                                   [ 60%]
tests/test_pages_have_rotation PASSED                                               [ 67%]
tests/test_native_text_detection PASSED                                             [ 73%]
tests/test_image_detection PASSED                                                   [ 80%]
tests/test_image_dpi PASSED                                                         [ 87%]
tests/test_has_any_native_text PASSED                                               [ 93%]
tests/test_has_any_images PASSED                                                    [100%]

================================== 15 passed in 0.xxs ====================================
```

### Notes

- `sample.pdf` is expected to be **unencrypted**. If your file is password-protected, `test_is_encrypted` will need updating.
- Native text / image presence depends on the actual content of `sample.pdf`; tests assert the _shape_ of results (booleans, counts, DPI > 0) rather than specific content values.
- Cannot verify test execution from this Windows terminal because the `.venv` Python symlinks to WSL.

### Next steps

- Run the tests in WSL and paste the output into this Checkpoint 3 section.
- If any test fails, inspect the failure and adjust `PdfInspector` or test expectations.
- Add rendering/preprocessing/benchmarking modules that consume `PdfInspectionResult`.

---

## How to use this file

Each new conversation should append a new "Checkpoint N" section above, describing:

- What was worked on
- Files created/modified
- Any commands run
- Anything blocked or pending
- Next steps for the following session
