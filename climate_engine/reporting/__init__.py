"""climate_engine.reporting — WeasyPrint + Jinja2 + SVG publication-grade PDF dossier engine."""
from __future__ import annotations

from .pdf_service import generate_dossier_pdf

__all__ = ["generate_dossier_pdf"]
