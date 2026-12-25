"""PDF rendering module for the document_processing package.

Public API:
    RenderConfig        - validated rendering parameters, resource limits,
                          and output settings for PDF page rendering.
    RenderResult        - structured outcome of rendering a single PDF page.
    PdfRenderer         - renders PDF pages to image artifacts.
    ArtifactWriter      - interface for writing rendered artifacts to storage.
    LocalArtifactWriter - filesystem implementation of ArtifactWriter.
    ArtifactReference   - lightweight locator for a rendered artifact.
    create_local_writer - factory for LocalArtifactWriter.
"""

from .artifact_writer import (
    ArtifactReference,
    ArtifactWriter,
    LocalArtifactWriter,
    create_local_writer,
)
from .config import RenderConfig
from .renderer import PdfRenderer
from .result import RenderResult

__all__ = [
    "RenderConfig",
    "RenderResult",
    "PdfRenderer",
    "ArtifactWriter",
    "LocalArtifactWriter",
    "ArtifactReference",
    "create_local_writer",
]
