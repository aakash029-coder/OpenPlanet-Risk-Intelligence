"""
climate_engine/api/routers/predict.py — /api/predict and /api/compute endpoints.

/api/compute: numbers-only fast path (no LLM, no Nominatim when coords supplied).
/api/predict: backward-compatible full endpoint (includes analyst summary).
"""
from __future__ import annotations

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRouter

from climate_engine.api._helpers import _data_unavailable
from climate_engine.api.compute import compute_city_projection
from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.schemas import PredictionRequest, SimulationResponse
from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.single_flight import single_flight_run

router = APIRouter()
_rate_limit = get_rate_limit_string()


@router.post("/api/compute", response_model=SimulationResponse, tags=["Simulation"])
@limiter.limit(_rate_limit)
async def compute_numbers(request: Request, req: PredictionRequest, response: Response):
    sf_key = (
        f"compute:{req.city.strip().lower()}:{round(float(req.lat or 0.0), 3)}:"
        f"{round(float(req.lng or 0.0), 3)}:{req.ssp}:{int(req.year)}:"
        f"{round(float(req.canopy), 1)}:{round(float(req.coolRoof), 1)}"
    )
    try:
        return await single_flight_run(
            sf_key,
            lambda: compute_city_projection(
                city=req.city,
                lat=req.lat,
                lng=req.lng,
                ssp=req.ssp,
                year=int(req.year),
                canopy=float(req.canopy),
                cool_roof=float(req.coolRoof),
                include_hex=True,
                include_ai=False,
                include_eras=True,
                strict_coords=True,
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc


@router.post("/api/predict", response_model=SimulationResponse, tags=["Simulation"])
@limiter.limit(_rate_limit)
async def predict(request: Request, req: PredictionRequest, response: Response):
    try:
        return await compute_city_projection(
            city=req.city,
            lat=req.lat,
            lng=req.lng,
            ssp=req.ssp,
            year=int(req.year),
            canopy=float(req.canopy),
            cool_roof=float(req.coolRoof),
            include_hex=True,
            include_ai=True,
            include_eras=True,
            strict_coords=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc
