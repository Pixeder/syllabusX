"""Tests for the PDF rendering module.

These tests exercise the full renderer component stack
(RenderConfig, RenderResult, PdfRenderer, LocalArtifactWriter)
against tests/sample.pdf. Rendered artifacts are written to a
temporary directory and cleaned up after each test.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from document_processing.rendering import (
    ArtifactReference,
    ArtifactWriter,
    LocalArtifactWriter,
    PdfRenderer,
    RenderConfig,
    RenderResult,
    create_local_writer,
)

SAMPLE_PDF = Path(__file__).parent / "sample.pdf"


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
def output_dir() -> Path:
    """Provide a fresh temporary output directory for each test."""
    tmp = Path(tempfile.mkdtemp(prefix="renderer_test_"))
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def config(output_dir: Path) -> RenderConfig:
    """Default low-DPI render config pointing at the temp output dir."""
    return RenderConfig(
        dpi=72,
        image_format="PNG",
        color_mode="RGB",
        additional_rotation=0,
        rendering_concurrency=1,
        max_in_memory_page_buffer=1,
        output_destination=output_dir,
    )


@pytest.fixture
def renderer(config: RenderConfig) -> PdfRenderer:
    return PdfRenderer(SAMPLE_PDF, config=config)


# --------------------------------------------------------------------------- #
# RenderConfig
# --------------------------------------------------------------------------- #
def test_render_config_defaults():
    cfg = RenderConfig()
    assert cfg.dpi == 200
    assert cfg.image_format == "PNG"
    assert cfg.color_mode == "RGB"
    assert cfg.additional_rotation == 0
    assert cfg.rendering_concurrency == 1
    assert cfg.max_in_memory_page_buffer == 1
    assert cfg.max_dimensions is None
    assert cfg.max_pixel_count is None
    assert cfg.output_destination is None
    assert cfg.page_range is None


def test_render_config_normalizes_values():
    cfg = RenderConfig(
        image_format="jpeg",
        color_mode="rgba",
        additional_rotation=90,
        rendering_concurrency=4,
        max_in_memory_page_buffer=2,
        max_dimensions=(1200, 1600),
        max_pixel_count=2_000_000,
        output_destination="/tmp/out",
        page_range=(1, 5),
    )
    assert cfg.image_format == "JPEG"
    assert cfg.color_mode == "RGBA"
    assert cfg.additional_rotation == 90
    assert cfg.rendering_concurrency == 4
    assert cfg.max_in_memory_page_buffer == 2
    assert cfg.max_dimensions == (1200, 1600)
    assert cfg.max_pixel_count == 2_000_000
    assert cfg.output_destination == Path("/tmp/out")
    assert cfg.page_range == (1, 5)


def test_render_config_rejects_invalid():
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        RenderConfig(dpi=0)
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(image_format="GIF")
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(color_mode="HSV")
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(additional_rotation=45)
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(rendering_concurrency=0)
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(page_range=(5, 1))
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(page_range=(0, 5))
    with pytest.raises(pydantic.ValidationError):
        RenderConfig(max_dimensions=(0, 100))


# --------------------------------------------------------------------------- #
# RenderResult
# --------------------------------------------------------------------------- #
def test_render_result_defaults():
    r = RenderResult(page_number=3)
    assert r.page_number == 3
    assert r.output_path is None
    assert r.width == 0
    assert r.height == 0
    assert r.dpi == 200
    assert r.image_format == "PNG"
    assert r.file_size_bytes == 0
    assert r.rendering_duration_seconds == 0.0
    assert r.status == "pending"
    assert r.errors == []
    assert r.is_successful is False


def test_render_result_no_image_buffer():
    """A persistent result must not carry an image buffer."""
    r = RenderResult(page_number=1, status="success")
    assert not hasattr(r, "image_buffer")
    assert not hasattr(r, "pixels")
    assert not hasattr(r, "image")


def test_render_result_serializable():
    r = RenderResult(
        page_number=2,
        output_path="/tmp/out/page_2.png",
        width=1654,
        height=2339,
        dpi=200,
        image_format="PNG",
        file_size_bytes=98765,
        rendering_duration_seconds=0.51,
        status="success",
    )
    payload = r.model_dump()
    restored = RenderResult.model_validate(payload)
    assert restored.page_number == 2
    assert restored.width == 1654
    assert restored.is_successful is True
    json_str = r.model_dump_json()
    assert "page_number" in json_str


def test_render_result_validation():
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        RenderResult(page_number=0)
    with pytest.raises(pydantic.ValidationError):
        RenderResult(page_number=1, width=-1)
    with pytest.raises(pydantic.ValidationError):
        RenderResult(page_number=1, dpi=0)
    with pytest.raises(pydantic.ValidationError):
        RenderResult(page_number=1, image_format="GIF")
    with pytest.raises(pydantic.ValidationError):
        RenderResult(page_number=1, status="weird")


# --------------------------------------------------------------------------- #
# PdfRenderer - lifecycle
# --------------------------------------------------------------------------- #
def test_renderer_open_close(renderer: PdfRenderer):
    renderer.open()
    assert renderer.page_count == 20
    renderer.close()


def test_renderer_context_manager(config: RenderConfig):
    with PdfRenderer(SAMPLE_PDF, config=config) as renderer:
        assert renderer.page_count == 20


def test_renderer_nonexistent_pdf(config: RenderConfig):
    with pytest.raises(FileNotFoundError):
        PdfRenderer(Path(__file__).parent / "does_not_exist.pdf", config=config).open()


# --------------------------------------------------------------------------- #
# PdfRenderer - single page
# --------------------------------------------------------------------------- #
def test_render_single_page(renderer: PdfRenderer, output_dir: Path):
    result = renderer.render_page(0)
    assert isinstance(result, RenderResult)
    assert result.page_number == 1
    assert result.status == "success", result.errors
    assert result.output_path is not None
    assert isinstance(result.output_path, str)
    assert result.width > 0
    assert result.height > 0
    assert result.dpi == 72
    assert result.image_format == "PNG"
    assert result.file_size_bytes > 0
    assert result.rendering_duration_seconds >= 0

    # Deterministic artifact name (URI string, not Path)
    assert result.output_path.endswith("_p0001.png")
    assert "_72dpi_" in result.output_path


def test_render_page_out_of_range(renderer: PdfRenderer):
    result = renderer.render_page(999)
    assert result.status == "failed"
    assert len(result.errors) > 0
    assert result.page_number == 1000


# --------------------------------------------------------------------------- #
# PdfRenderer - page range
# --------------------------------------------------------------------------- #
def test_render_page_range(renderer: PdfRenderer, output_dir: Path):
    results = renderer.render_page_range(1, 3)
    assert len(results) == 3
    assert [r.page_number for r in results] == [1, 2, 3]
    for r in results:
        assert r.status == "success", r.errors
        assert r.output_path is not None
        assert isinstance(r.output_path, str)
        assert r.width > 0 and r.height > 0


def test_render_page_range_invalid(renderer: PdfRenderer):
    with pytest.raises(ValueError):
        renderer.render_page_range(0, 5)
    with pytest.raises(ValueError):
        renderer.render_page_range(5, 1)
    with pytest.raises(ValueError):
        renderer.render_page_range(1, 1000)


# --------------------------------------------------------------------------- #
# PdfRenderer - whole document
# --------------------------------------------------------------------------- #
def test_render_document(renderer: PdfRenderer, output_dir: Path):
    results = renderer.render_document()
    assert len(results) == 20
    assert [r.page_number for r in results] == list(range(1, 21))
    failures = [r for r in results if r.status != "success"]
    assert not failures, [r.errors for r in failures]
    uris = [r.output_path for r in results]
    assert all(u is not None and isinstance(u, str) for u in uris)


# --------------------------------------------------------------------------- #
# PdfRenderer - incremental
# --------------------------------------------------------------------------- #
def test_render_incremental(renderer: PdfRenderer):
    yielded = list(renderer.render_incremental([0, 1, 2]))
    assert len(yielded) == 3
    assert [r.page_number for r in yielded] == [1, 2, 3]
    assert all(r.status == "success" for r in yielded)


# --------------------------------------------------------------------------- #
# PdfRenderer - concurrency
# --------------------------------------------------------------------------- #
def test_render_concurrency(output_dir: Path):
    config = RenderConfig(
        dpi=72, rendering_concurrency=4, output_destination=output_dir
    )
    with PdfRenderer(SAMPLE_PDF, config=config) as renderer:
        results = renderer.render_pages([0, 1, 2, 3])
    assert len(results) == 4
    assert all(r.status == "success" for r in results)


# --------------------------------------------------------------------------- #
# PdfRenderer - page failure isolation
# --------------------------------------------------------------------------- #
def test_page_failure_isolation(renderer: PdfRenderer):
    results = renderer.render_pages([0, 999])
    by_number = {r.page_number: r for r in results}
    assert by_number[1].status == "success"
    failed = by_number[1000]
    assert failed.status == "failed"
    assert len(failed.errors) > 0
    assert failed.page_number == 1000


# --------------------------------------------------------------------------- #
# PdfRenderer - pages_per_task batching
# --------------------------------------------------------------------------- #
def test_pages_per_task(output_dir: Path):
    config = RenderConfig(dpi=72, output_destination=output_dir)
    with PdfRenderer(SAMPLE_PDF, config=config, pages_per_task=5) as renderer:
        results = renderer.render_document()
    assert len(results) == 20
    assert all(r.status == "success" for r in results)


# --------------------------------------------------------------------------- #
# LocalArtifactWriter
# --------------------------------------------------------------------------- #
def test_artifact_writer_interface_not_instantiable():
    with pytest.raises(TypeError):
        ArtifactWriter()


def test_artifact_writer_write_read_delete(output_dir: Path):
    writer = LocalArtifactWriter(
        output_dir=output_dir, source_stem="sample", extension="png"
    )
    data = b"\x89PNG\r\n\x1a\nfake-png-bytes"
    ref = writer.write_artifact(page_number=1, data=data, format="PNG")

    assert isinstance(ref, ArtifactReference)
    assert ref.page_number == 1
    assert ref.size_bytes == len(data)
    assert ref.format == "PNG"
    assert Path(ref.uri).exists()

    # Deterministic naming
    assert writer.artifact_path(1) == ref.uri

    # Read back
    assert writer.read_artifact(ref.uri) == data
    assert writer.artifact_exists(ref.uri)

    # Delete
    writer.delete_artifact(ref.uri)
    assert not writer.artifact_exists(ref.uri)


def test_artifact_writer_deterministic_naming(output_dir: Path):
    writer = LocalArtifactWriter(
        output_dir=output_dir, source_stem="sample", extension="png"
    )
    p1 = writer.artifact_path(1)
    p5 = writer.artifact_path(5)
    p100 = writer.artifact_path(100)
    assert "sample_p0001.png" in p1
    assert "sample_p0005.png" in p5
    assert "sample_p0100.png" in p100


def test_artifact_writer_atomic_no_temp_leftovers(output_dir: Path):
    writer = LocalArtifactWriter(
        output_dir=output_dir, source_stem="sample", extension="png"
    )
    before = set(output_dir.glob(".render_tmp_*")) if output_dir.exists() else set()
    ref = writer.write_artifact(page_number=3, data=b"bytes", format="PNG")
    after = set(output_dir.glob(".render_tmp_*"))
    assert before == after
    assert Path(ref.uri).exists()


def test_artifact_writer_cleanup_preserves_artifacts(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    writer = LocalArtifactWriter(
        output_dir=output_dir, source_stem="sample", extension="png"
    )

    good = output_dir / "sample_p0001.png"
    good.write_bytes(b"good-artifact")
    t1 = output_dir / ".render_tmp_orphan1.png"
    t2 = output_dir / ".render_tmp_orphan2.png"
    t1.write_bytes(b"tmp1")
    t2.write_bytes(b"tmp2")

    removed = writer.cleanup_abandoned()
    assert removed == 2
    assert not t1.exists()
    assert not t2.exists()
    assert good.exists()
    assert good.read_bytes() == b"good-artifact"


def test_create_local_writer(output_dir: Path):
    writer = create_local_writer(output_dir, source_stem="sample", extension="png")
    assert isinstance(writer, LocalArtifactWriter)
    assert writer.source_stem == "sample"
    assert writer.extension == "png"

    writer2 = create_local_writer(output_dir)
    assert writer2.source_stem == "document"


def test_artifact_writer_independent_of_renderer():
    import document_processing.rendering.artifact_writer as mod

    renderer_refs = [
        name for name in dir(mod) if "Renderer" in name or "renderer" in name
    ]
    assert renderer_refs == []


# --------------------------------------------------------------------------- #
# End-to-end: renderer + artifact writer together
# --------------------------------------------------------------------------- #
def test_end_to_end_render_and_read_back(renderer: PdfRenderer, output_dir: Path):
    from document_processing.rendering import create_local_writer

    writer = create_local_writer(output_dir, source_stem="sample", extension="png")
    result = renderer.render_page(0)
    assert result.status == "success"
    assert result.output_path is not None

    # Re-read through the writer (component 4) independently of the renderer
    data = writer.read_artifact(result.output_path)
    assert len(data) == result.file_size_bytes
    assert writer.artifact_exists(result.output_path)
