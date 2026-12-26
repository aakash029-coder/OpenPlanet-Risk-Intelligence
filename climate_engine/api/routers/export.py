"""
climate_engine/api/routers/export.py — POST /api/export/pdf (WeasyPrint Risk Dossier).

Streams a publication-grade A4 PDF computed strictly from the canonical backend
physics engine (Dashboard === Excel === PDF parity).
"""
from __future__ import annotations

import asyncio
import gc
import logging
from typing import Literal, Optional

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field, field_validator

from climate_engine.api._helpers import _data_unavailable
from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.security import limiter
from climate_engine.reporting import generate_dossier_pdf

logger = logging.getLogger(__name__)
router = APIRouter()
# CPU-heavy WeasyPrint rendering: tight per-IP ceiling (12/min) protects free-tier workers.
_PDF_RATE_LIMIT = "12/minute"
# Container OOM protection: allow at most 2 concurrent WeasyPrint renders; queue up to 90s.
_PDF_RENDER_SEMAPHORE: Optional[asyncio.Semaphore] = None
_PDF_SEMAPHORE_LOOP_ID: Optional[int] = None
_PDF_WAIT_TIMEOUT_S = 90.0


def _get_pdf_semaphore() -> asyncio.Semaphore:
    global _PDF_RENDER_SEMAPHORE, _PDF_SEMAPHORE_LOOP_ID
    loop_id = id(asyncio.get_running_loop())
    if _PDF_RENDER_SEMAPHORE is None or _PDF_SEMAPHORE_LOOP_ID != loop_id:
        _PDF_RENDER_SEMAPHORE = asyncio.Semaphore(2)
        _PDF_SEMAPHORE_LOOP_ID = loop_id
    return _PDF_RENDER_SEMAPHORE


class CompareCityItem(BaseModel):
    city: str = Field(..., min_length=1, max_length=200)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)


class PdfDossierRequest(BaseModel):
    city: str = Field(..., min_length=1, max_length=200)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    year: Literal[2030, 2040, 2050] = 2050
    ssp: str = Field("SSP2-4.5", min_length=4, max_length=20)
    canopy_pct: float = Field(0.0, ge=0.0, le=100.0)
    cool_roof_pct: float = Field(0.0, ge=0.0, le=100.0)
    discount_rate: Literal[0, 3, 5] = 0
    cover_map_data_url: Optional[str] = Field(None, max_length=12_000_000)
    h3_map_data_url: Optional[str] = Field(None, max_length=12_000_000)
    map_image_data_url: Optional[str] = Field(None, max_length=12_000_000)
    share_url: Optional[str] = Field(None, max_length=1000)
    h3_resolution: Optional[int] = Field(None, ge=0, le=15)
    h3_cell_count: Optional[int] = Field(None, ge=0, le=100_000)
    compare_cities: Optional[list[CompareCityItem]] = Field(None, max_length=4)

    @field_validator("share_url")
    @classmethod
    def _validate_share_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not s:
            return None
        if s.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            return s
        raise ValueError("share_url must use https:// (or localhost in development).")


@router.post("/api/export/pdf", tags=["Export"])
@limiter.limit(_PDF_RATE_LIMIT)
async def export_pdf_dossier(
    request: Request,
    req: PdfDossierRequest,
    response: Response,
):
    sem = _get_pdf_semaphore()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=_PDF_WAIT_TIMEOUT_S)
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=503,
            detail="PDF render queue is busy; please retry in a moment.",
        ) from exc

    try:
        pdf_bytes, filename = await generate_dossier_pdf(
            city=req.city,
            lat=req.lat,
            lng=req.lng,
            ssp=req.ssp,
            year=req.year,
            canopy_pct=req.canopy_pct,
            cool_roof_pct=req.cool_roof_pct,
            discount_rate=req.discount_rate,
            cover_map_data_url=req.cover_map_data_url,
            h3_map_data_url=req.h3_map_data_url,
            map_image_data_url=req.map_image_data_url,
            share_url=req.share_url,
            h3_resolution=req.h3_resolution,
            h3_cell_count=req.h3_cell_count,
            compare_cities=[c.model_dump() for c in req.compare_cities] if req.compare_cities else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc
    except Exception as exc:
        logger.exception("[export/pdf] WeasyPrint dossier generation failed: %s", exc)
        raise HTTPException(status_code=500, detail="PDF dossier generation failed.") from exc
    finally:
        sem.release()
        # Keep RSS flat on 16 GB free-tier containers after heavy Cairo/Pango PDF builds.
        gc.collect()

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
