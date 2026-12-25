"""Pre-launch security & abuse hardening regression tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from starlette.requests import Request

from climate_engine.api.routers.export import PdfDossierRequest
from climate_engine.api.security import client_ip_key
from climate_engine.reporting.pdf_service import _REPORTING_DIR, _safe_weasyprint_url_fetcher


def test_weasyprint_url_fetcher_blocks_ssrf_and_lfi() -> None:
    rep_uri = Path(_REPORTING_DIR).resolve().as_uri()
    blocked_urls = [
        "file:///etc/passwd",
        "file:///tmp/secret.env",
        f"{rep_uri}/../../.env",
        f"{rep_uri}/%2e%2e/%2e%2e/.env",
        "http://169.254.169.254/latest/meta-data/",
        "https://evil.example.com/pixel.png",
        "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==",
        "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciPjwvc3ZnPg==",
        "data:text/html;image/png,alert(1)",
    ]
    for bad in blocked_urls:
        with pytest.raises(ValueError):
            _safe_weasyprint_url_fetcher(bad)


def test_weasyprint_url_fetcher_allows_png_data_uri() -> None:
    # 1x1 transparent PNG
    tiny_png = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    res = _safe_weasyprint_url_fetcher(tiny_png)
    ct = res.headers.get("Content-Type", "") if hasattr(res, "headers") else res.get("mime_type", "")
    assert "image/png" in ct


def test_pdf_request_schema_strict_validation() -> None:
    valid = PdfDossierRequest(
        city="London, UK",
        lat=51.5074,
        lng=-0.1278,
        year=2050,
        ssp="SSP2-4.5",
        discount_rate=3,
        share_url="https://openplanetrisk.com/dashboard?city=London",
    )
    assert valid.year == 2050
    assert valid.discount_rate == 3

    for bad_kwargs in (
        {"year": 2075},
        {"year": 2029},
        {"discount_rate": 7},
        {"share_url": "javascript:alert(1)"},
        {"share_url": "file:///etc/passwd"},
        {"canopy_pct": 120.0},
        {"compare_cities": [{"city": f"C{i}", "lat": 0.0, "lng": 0.0} for i in range(5)]},
    ):
        with pytest.raises(ValidationError):
            PdfDossierRequest(city="Test", lat=10.0, lng=10.0, **bad_kwargs)


def test_client_ip_key_resists_xff_leftmost_spoofing() -> None:
    # Attacker prepends 1.1.1.1; proxy appends real client 203.0.113.42, then internal hop 10.0.0.1
    scope_spoof = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.42, 10.0.0.1")],
        "client": ("10.0.0.1", 12345),
    }
    assert client_ip_key(Request(scope_spoof)) == "203.0.113.42"

    # Trusted edge header takes precedence over X-Forwarded-For
    scope_cf = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [
            (b"cf-connecting-ip", b"198.51.100.7"),
            (b"x-forwarded-for", b"1.1.1.1, 203.0.113.42"),
        ],
        "client": ("10.0.0.1", 12345),
    }
    assert client_ip_key(Request(scope_cf)) == "198.51.100.7"
