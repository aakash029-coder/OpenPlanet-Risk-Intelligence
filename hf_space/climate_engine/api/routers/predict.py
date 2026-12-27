"""
climate_engine/api/routers/predict.py — /api/predict and /api/compute endpoints.

/api/compute: numbers-only fast path (no LLM, no Nominatim when coords supplied).
/api/predict: backward-compatible full endpoint (includes analyst summary).
"""
from __future__ import annotations

import time
from collections import OrderedDict

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRouter

from climate_engine.api._helpers import _data_unavailable, _rate_limited, _rate_limited_client_fetch
from climate_engine.api.compute import compute_city_projection
from climate_engine.api.errors import ScientificDataUnavailableError, UpstreamRateLimitError
from climate_engine.api.schemas import PredictionRequest, SimulationResponse
from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.single_flight import single_flight_run
from climate_engine.services.cmip6_service import ingest_client_climate_payload

router = APIRouter()
_rate_limit = get_rate_limit_string()

# Lightweight bounded LRU cache for repeated /api/compute hits (returns in <1s with 0 HTTP calls).
_COMPUTE_LRU: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_COMPUTE_LRU_MAX = 64
_COMPUTE_LRU_TTL_S = 3600.0


def _lru_get(key: str) -> dict | None:
    entry = _COMPUTE_LRU.get(key)
    if entry is None:
        return None
    ts, payload = entry
    if (time.monotonic() - ts) > _COMPUTE_LRU_TTL_S:
        _COMPUTE_LRU.pop(key, None)
        return None
    _COMPUTE_LRU.move_to_end(key)
    return payload


def _lru_set(key: str, payload: dict) -> None:
    _COMPUTE_LRU[key] = (time.monotonic(), payload)
    _COMPUTE_LRU.move_to_end(key)
    while len(_COMPUTE_LRU) > _COMPUTE_LRU_MAX:
        _COMPUTE_LRU.popitem(last=False)


@router.post("/api/compute", response_model=SimulationResponse, tags=["Simulation"])
@limiter.limit(_rate_limit)
async def compute_numbers(request: Request, req: PredictionRequest, response: Response):
    t0 = time.perf_counter()
    has_client_payload = req.client_climate_payload is not None
    if has_client_payload:
        try:
            ingest_client_climate_payload(req.lat, req.lng, req.client_climate_payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    sf_key = (
        f"compute:{req.city.strip().lower()}:{round(float(req.lat or 0.0), 3)}:"
        f"{round(float(req.lng or 0.0), 3)}:{req.ssp}:{int(req.year)}:"
        f"{round(float(req.canopy), 1)}:{round(float(req.coolRoof), 1)}"
    )
    if not has_client_payload:
        cached = _lru_get(sf_key)
        if cached is not None:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            response.headers["X-Compute-Timing"] = f"total={elapsed_ms:.1f}ms;cache=hit"
            return cached

    async def _run_compute():
        return await compute_city_projection(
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
        )

    try:
        result = await (_run_compute() if has_client_payload else single_flight_run(sf_key, _run_compute))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except UpstreamRateLimitError as exc:
        if exc.client_fetch:
            return _rate_limited_client_fetch(str(exc), exc.retry_after_s, exc.client_fetch)
        raise _rate_limited(str(exc), exc.retry_after_s) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc

    if isinstance(result, dict):
        _lru_set(sf_key, result)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    response.headers["X-Compute-Timing"] = f"total={elapsed_ms:.1f}ms;cache=miss"
    return result


@router.post("/api/predict", response_model=SimulationResponse, tags=["Simulation"])
@limiter.limit(_rate_limit)
async def predict(request: Request, req: PredictionRequest, response: Response):
    if req.client_climate_payload is not None:
        try:
            ingest_client_climate_payload(req.lat, req.lng, req.client_climate_payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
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
    except UpstreamRateLimitError as exc:
        if exc.client_fetch:
            return _rate_limited_client_fetch(str(exc), exc.retry_after_s, exc.client_fetch)
        raise _rate_limited(str(exc), exc.retry_after_s) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc
