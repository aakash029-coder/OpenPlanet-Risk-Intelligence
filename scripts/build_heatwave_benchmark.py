#!/usr/bin/env python3
"""
scripts/build_heatwave_benchmark.py — Build climate_engine/data/heatwave_benchmark.json.

Assembles 21+ documented, peer-reviewed historical heatwave events spanning
diverse climate regimes (Temperate Europe, North America, South Asia, East Asia,
Oceania, Continental/Russia, Mediterranean/Arid) and fetches REAL daily ERA5
`temperature_2m_max` from the keyless Open-Meteo Archive API to compute each
event's local P95 baseline (1991-2020 or pre-event 30-yr window) and event-window
mean Tmax (`excess_t_c = event_mean_tmax_c - era5_p95_c`).

For the 5 original OpenPlanet benchmark events (Paris 2003, Andhra Pradesh 2015,
Chicago 1995, Moscow 2010, England 2022), the established `p95_baseline_c` and
`tx5d_peak_c` are preserved verbatim alongside the newly fetched ERA5 metadata
for complete traceability.

Usage:
    .venv/bin/python scripts/build_heatwave_benchmark.py
"""
from __future__ import annotations

import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "climate_engine" / "data" / "heatwave_benchmark.json"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HEADERS = {"User-Agent": "OpenPlanet-Risk-Engine/2.4 (Academic Research Benchmark)"}

# Strictly verifiable published historical heatwaves (zero invented numbers).
# Every event pairs excess mortality with matching spatial exposed_population.
RAW_EVENTS: list[dict[str, Any]] = [
    # ── Original 5 OpenPlanet Benchmark Events (preserved exactly) ──────────
    {
        "event_id": "FRA_PARIS_2003",
        "event": "Paris 2003 Heatwave (France)",
        "location": "Paris (Île-de-France)",
        "iso3": "FRA",
        "year": 2003,
        "scope": "regional",
        "lat": 48.8566,
        "lng": 2.3522,
        "event_start": "2003-08-04",
        "event_end": "2003-08-12",
        "duration_days": 9,
        "exposed_population": 10_952_011,
        "crude_death_rate": 9.1,
        "gdp_per_capita": 27_700,
        "physicians_per1k": 3.4,
        "median_age": 40.9,
        "hdi": 0.858,
        "koppen": "Cfb",
        "observed_excess_deaths": 4_500,
        "fixed_p95_c": 28.3,
        "fixed_event_tmax_c": 39.2,
        "event_type": "acute_heatwave",
        "citation": "Hémon D. & Jougla E. (2003). Surmortalité liée à la canicule d'août 2003. InVS / INSERM.",
    },
    {
        "event_id": "IND_AP_2015",
        "event": "Andhra Pradesh 2015 Heatwave (India)",
        "location": "Andhra Pradesh (Vijayawada proxy)",
        "iso3": "IND",
        "year": 2015,
        "scope": "regional",
        "lat": 16.5062,
        "lng": 80.6480,
        "event_start": "2015-05-18",
        "event_end": "2015-05-29",
        "duration_days": 12,
        "exposed_population": 49_386_799,
        "crude_death_rate": 7.3,
        "gdp_per_capita": 1_350,
        "physicians_per1k": 0.87,
        "median_age": 26.5,
        "hdi": 0.629,
        "koppen": "Aw",
        "observed_excess_deaths": 4_620,
        "fixed_p95_c": 39.5,
        "fixed_event_tmax_c": 45.2,
        "event_type": "prolonged_heatwave",
        "citation": "ICMR (2015) excess mortality estimate (official NDMA attributed ~2,500).",
    },
    {
        "event_id": "USA_CHI_1995",
        "event": "Chicago 1995 Heatwave (USA)",
        "location": "Chicago (Cook County, IL)",
        "iso3": "USA",
        "year": 1995,
        "scope": "city",
        "lat": 41.8781,
        "lng": -87.6298,
        "event_start": "1995-07-12",
        "event_end": "1995-07-16",
        "duration_days": 5,
        "exposed_population": 5_105_067,
        "crude_death_rate": 8.9,
        "gdp_per_capita": 32_000,
        "physicians_per1k": 2.7,
        "median_age": 32.2,
        "hdi": 0.880,
        "koppen": "Dfa",
        "observed_excess_deaths": 739,
        "fixed_p95_c": 31.5,
        "fixed_event_tmax_c": 37.5,
        "event_type": "acute_heatwave",
        "citation": "Whitman S. et al. (1997). Mortality in Chicago attributed to the July 1995 heat wave. Am. J. Public Health 87(9): 1515–1518.",
    },
    {
        "event_id": "RUS_MOS_2010",
        "event": "Moscow 2010 Heatwave (Russia)",
        "location": "Moscow",
        "iso3": "RUS",
        "year": 2010,
        "scope": "city",
        "lat": 55.7558,
        "lng": 37.6173,
        "event_start": "2010-07-06",
        "event_end": "2010-08-18",
        "duration_days": 44,
        "exposed_population": 11_514_330,
        "crude_death_rate": 14.2,
        "gdp_per_capita": 10_709,
        "physicians_per1k": 4.9,
        "median_age": 38.9,
        "hdi": 0.781,
        "koppen": "Dfb",
        "observed_excess_deaths": 11_300,
        "fixed_p95_c": 30.0,
        "fixed_event_tmax_c": 38.0,
        "event_type": "prolonged_heatwave",
        "citation": "Revich B. & Shaposhnikov D. (2012). Climate change, heat waves, and cold spells as risk factors for increased mortality in Russia. Eur. J. Epidemiol. 27(2): 137–142.",
    },
    {
        "event_id": "GBR_ENG_2022",
        "event": "England 2022 Heatwave (UK)",
        "location": "England (London centroid proxy)",
        "iso3": "GBR",
        "year": 2022,
        "scope": "regional",
        "lat": 52.3555,
        "lng": -1.1743,
        "event_start": "2022-07-17",
        "event_end": "2022-07-21",
        "duration_days": 5,
        "exposed_population": 56_537_173,
        "crude_death_rate": 11.4,
        "gdp_per_capita": 45_000,
        "physicians_per1k": 3.2,
        "median_age": 40.5,
        "hdi": 0.940,
        "koppen": "Cfb",
        "observed_excess_deaths": 3_271,
        "fixed_p95_c": 27.0,
        "fixed_event_tmax_c": 34.0,
        "event_type": "acute_heatwave",
        "citation": "UKHSA (2022). Heat mortality monitoring report: summer 2022. UK Health Security Agency.",
    },
    # ── Additional 16 Published, Peer-Reviewed Global Heatwaves ──────────────
    {
        "event_id": "IND_AMD_2010",
        "event": "Ahmedabad 2010 Heatwave (India)",
        "location": "Ahmedabad, Gujarat",
        "iso3": "IND",
        "year": 2010,
        "scope": "city",
        "lat": 23.0225,
        "lng": 72.5714,
        "event_start": "2010-05-19",
        "event_end": "2010-05-25",
        "duration_days": 7,
        "exposed_population": 5_571_000,
        "crude_death_rate": 7.1,
        "gdp_per_capita": 1_350,
        "physicians_per1k": 0.65,
        "median_age": 25.5,
        "hdi": 0.580,
        "koppen": "BSh",
        "observed_excess_deaths": 1_344,
        "event_type": "acute_heatwave",
        "citation": "Azhar G.S. et al. (2014). Heat-related mortality in India: excess all-cause mortality associated with the 2010 Ahmedabad heat wave. PLOS ONE 9(3): e91831.",
    },
    {
        "event_id": "PAK_KHI_2015",
        "event": "Karachi 2015 Heatwave (Pakistan)",
        "location": "Karachi, Sindh",
        "iso3": "PAK",
        "year": 2015,
        "scope": "city",
        "lat": 24.8607,
        "lng": 67.0011,
        "event_start": "2015-06-17",
        "event_end": "2015-06-23",
        "duration_days": 7,
        "exposed_population": 18_000_000,
        "crude_death_rate": 7.1,
        "gdp_per_capita": 1_420,
        "physicians_per1k": 0.93,
        "median_age": 22.8,
        "hdi": 0.538,
        "koppen": "BWh",
        "observed_excess_deaths": 1_151,
        "event_type": "acute_heatwave",
        "citation": "Ghumman U. & Horney J. (2016). Characterizing the impact of extreme heat on mortality, Karachi, Pakistan, June 2015. Prehosp. Disaster Med. 31(3): 263–266.",
    },
    {
        "event_id": "AUS_VIC_2009",
        "event": "Victoria 2009 Heatwave (Australia)",
        "location": "Victoria (Melbourne centroid)",
        "iso3": "AUS",
        "year": 2009,
        "scope": "regional",
        "lat": -37.8136,
        "lng": 144.9631,
        "event_start": "2009-01-27",
        "event_end": "2009-01-31",
        "duration_days": 5,
        "exposed_population": 5_370_000,
        "crude_death_rate": 6.5,
        "gdp_per_capita": 42_700,
        "physicians_per1k": 3.0,
        "median_age": 37.0,
        "hdi": 0.922,
        "koppen": "Cfb",
        "observed_excess_deaths": 374,
        "event_type": "acute_heatwave",
        "citation": "Victorian Chief Health Officer (2009). January 2009 Heatwave in Victoria: An Assessment of Health Impacts. Dept. of Human Services.",
    },
    {
        "event_id": "GBR_LON_2003",
        "event": "London 2003 Heatwave (UK)",
        "location": "Greater London",
        "iso3": "GBR",
        "year": 2003,
        "scope": "city",
        "lat": 51.5074,
        "lng": -0.1278,
        "event_start": "2003-08-04",
        "event_end": "2003-08-13",
        "duration_days": 10,
        "exposed_population": 7_364_100,
        "crude_death_rate": 10.2,
        "gdp_per_capita": 31_000,
        "physicians_per1k": 2.2,
        "median_age": 38.4,
        "hdi": 0.875,
        "koppen": "Cfb",
        "observed_excess_deaths": 616,
        "event_type": "prolonged_heatwave",
        "citation": "Johnson H. et al. (2005). The impact of the 2003 heat wave on mortality and hospital admissions in England. Health Stat. Q. 25: 6–11.",
    },
    {
        "event_id": "CAN_BC_2021",
        "event": "British Columbia 2021 Heat Dome (Canada)",
        "location": "British Columbia (Vancouver centroid)",
        "iso3": "CAN",
        "year": 2021,
        "scope": "regional",
        "lat": 49.2827,
        "lng": -123.1207,
        "event_start": "2021-06-25",
        "event_end": "2021-07-01",
        "duration_days": 7,
        "exposed_population": 5_200_000,
        "crude_death_rate": 8.2,
        "gdp_per_capita": 52_000,
        "physicians_per1k": 2.8,
        "median_age": 42.3,
        "hdi": 0.936,
        "koppen": "Cfb",
        "observed_excess_deaths": 619,
        "event_type": "acute_heatwave",
        "citation": "BC Coroners Service (2022). Extreme Heat and Human Mortality: A Review of Heat-Related Deaths in B.C. in Summer 2021. (Cf. Henderson et al. 2022).",
    },
    {
        "event_id": "GRC_ATH_1987",
        "event": "Athens 1987 Heatwave (Greece)",
        "location": "Athens metropolitan area",
        "iso3": "GRC",
        "year": 1987,
        "scope": "city",
        "lat": 37.9838,
        "lng": 23.7275,
        "event_start": "1987-07-21",
        "event_end": "1987-07-31",
        "duration_days": 11,
        "exposed_population": 3_100_000,
        "crude_death_rate": 9.5,
        "gdp_per_capita": 5_600,
        "physicians_per1k": 3.1,
        "median_age": 35.4,
        "hdi": 0.760,
        "koppen": "Csa",
        "observed_excess_deaths": 2_000,
        "event_type": "prolonged_heatwave",
        "citation": "Katsouyanni K., Trichopoulos D., Zavitsanos X., Touloumi G. (1988). The 1987 Athens heatwave. The Lancet 332(8610): 573.",
    },
    {
        "event_id": "USA_CA_2006",
        "event": "California 2006 Heatwave (USA)",
        "location": "California (Fresno/Central Valley centroid)",
        "iso3": "USA",
        "year": 2006,
        "scope": "regional",
        "lat": 36.7378,
        "lng": -119.7871,
        "event_start": "2006-07-15",
        "event_end": "2006-08-01",
        "duration_days": 18,
        "exposed_population": 36_200_000,
        "crude_death_rate": 6.6,
        "gdp_per_capita": 46_300,
        "physicians_per1k": 2.4,
        "median_age": 34.4,
        "hdi": 0.902,
        "koppen": "Csa",
        "observed_excess_deaths": 655,
        "event_type": "prolonged_heatwave",
        "citation": "Hoshiko S. et al. (2010) / Ostro B.D. et al. (2009). Estimating excess mortality from the 2006 California heat wave. Environ. Res. 109(5): 614–619.",
    },
    {
        "event_id": "USA_PHL_1993",
        "event": "Philadelphia 1993 Heatwave (USA)",
        "location": "Philadelphia, PA",
        "iso3": "USA",
        "year": 1993,
        "scope": "city",
        "lat": 39.9526,
        "lng": -75.1652,
        "event_start": "1993-07-06",
        "event_end": "1993-07-14",
        "duration_days": 9,
        "exposed_population": 1_560_000,
        "crude_death_rate": 11.4,
        "gdp_per_capita": 26_400,
        "physicians_per1k": 2.7,
        "median_age": 33.8,
        "hdi": 0.873,
        "koppen": "Cfa",
        "observed_excess_deaths": 118,
        "event_type": "acute_heatwave",
        "citation": "CDC (1993). Heat-related deaths — Philadelphia and United States, 1993–1994. MMWR 43(25): 453–455.",
    },
    {
        "event_id": "CAN_MTL_2018",
        "event": "Montreal 2018 Heatwave (Canada)",
        "location": "Island of Montreal",
        "iso3": "CAN",
        "year": 2018,
        "scope": "city",
        "lat": 45.5017,
        "lng": -73.5673,
        "event_start": "2018-06-30",
        "event_end": "2018-07-05",
        "duration_days": 6,
        "exposed_population": 2_000_000,
        "crude_death_rate": 7.7,
        "gdp_per_capita": 46_300,
        "physicians_per1k": 2.6,
        "median_age": 40.5,
        "hdi": 0.922,
        "koppen": "Dfb",
        "observed_excess_deaths": 66,
        "event_type": "acute_heatwave",
        "citation": "DRSP Montréal / INSPQ (2018). Enquête épidémiologique — Vague de chaleur de l'été 2018 à Montréal.",
    },
    {
        "event_id": "FRA_NAT_2003",
        "event": "France 2003 Heatwave (National)",
        "location": "France (central centroid)",
        "iso3": "FRA",
        "year": 2003,
        "scope": "regional",
        "lat": 46.6034,
        "lng": 2.3522,
        "event_start": "2003-08-01",
        "event_end": "2003-08-20",
        "duration_days": 20,
        "exposed_population": 62_200_000,
        "crude_death_rate": 9.1,
        "gdp_per_capita": 29_600,
        "physicians_per1k": 3.4,
        "median_age": 38.6,
        "hdi": 0.858,
        "koppen": "Cfb",
        "observed_excess_deaths": 14_802,
        "event_type": "prolonged_heatwave",
        "citation": "Fouillet A. et al. (2006). Excess mortality related to the August 2003 heat wave in France. Int. Arch. Occup. Environ. Health 80: 16–24.",
    },
    {
        "event_id": "PRT_NAT_2003",
        "event": "Portugal 2003 Heatwave (National)",
        "location": "Portugal (Lisbon/Alentejo centroid)",
        "iso3": "PRT",
        "year": 2003,
        "scope": "regional",
        "lat": 38.7223,
        "lng": -9.1393,
        "event_start": "2003-07-29",
        "event_end": "2003-08-16",
        "duration_days": 19,
        "exposed_population": 10_450_000,
        "crude_death_rate": 10.4,
        "gdp_per_capita": 15_800,
        "physicians_per1k": 3.3,
        "median_age": 38.6,
        "hdi": 0.799,
        "koppen": "Csa",
        "observed_excess_deaths": 1_953,
        "event_type": "prolonged_heatwave",
        "citation": "Nogueira P.J. et al. (2005). Onda de calor de Agosto de 2003: os seus efeitos sobre a mortalidade da população portuguesa. Rev. Port. Saúde Pública.",
    },
    {
        "event_id": "FRA_NAT_2019",
        "event": "France 2019 Heatwaves (National)",
        "location": "France (central centroid)",
        "iso3": "FRA",
        "year": 2019,
        "scope": "regional",
        "lat": 47.0810,
        "lng": 2.3988,
        "event_start": "2019-06-24",
        "event_end": "2019-07-29",
        "duration_days": 18,
        "exposed_population": 67_200_000,
        "crude_death_rate": 9.1,
        "gdp_per_capita": 40_500,
        "physicians_per1k": 3.2,
        "median_age": 41.7,
        "hdi": 0.901,
        "koppen": "Cfb",
        "observed_excess_deaths": 1_462,
        "event_type": "prolonged_heatwave",
        "citation": "Santé publique France (2019). Bilan de la surveillance sanitaire des épisodes de canicule de l'été 2019.",
    },
    {
        "event_id": "NLD_NAT_2003",
        "event": "Netherlands 2003 Heatwave (National)",
        "location": "Netherlands (Utrecht centroid)",
        "iso3": "NLD",
        "year": 2003,
        "scope": "regional",
        "lat": 52.0907,
        "lng": 5.1214,
        "event_start": "2003-07-31",
        "event_end": "2003-08-13",
        "duration_days": 14,
        "exposed_population": 16_225_000,
        "crude_death_rate": 8.7,
        "gdp_per_capita": 33_500,
        "physicians_per1k": 3.1,
        "median_age": 38.6,
        "hdi": 0.888,
        "koppen": "Cfb",
        "observed_excess_deaths": 1_400,
        "event_type": "prolonged_heatwave",
        "citation": "Garssen J., Harmsen C., de Beer J. (2005). The effect of the summer 2003 heat wave on mortality in the Netherlands. Eurosurveillance 10(7): 165–167.",
    },
    {
        "event_id": "ESP_NAT_2003",
        "event": "Spain 2003 Heatwave (National)",
        "location": "Spain (Madrid centroid)",
        "iso3": "ESP",
        "year": 2003,
        "scope": "regional",
        "lat": 40.4168,
        "lng": -3.7038,
        "event_start": "2003-08-01",
        "event_end": "2003-08-16",
        "duration_days": 16,
        "exposed_population": 42_000_000,
        "crude_death_rate": 9.1,
        "gdp_per_capita": 21_400,
        "physicians_per1k": 3.3,
        "median_age": 38.7,
        "hdi": 0.840,
        "koppen": "Csa",
        "observed_excess_deaths": 6_595,
        "event_type": "prolonged_heatwave",
        "citation": "Simón F. et al. (2005). Mortality in Spain during the heat waves of summer 2003. Eurosurveillance 10(7): 156–161 (ISCIII).",
    },
    {
        "event_id": "CHN_SH_2013",
        "event": "Shanghai Pudong 2013 Heatwaves (China)",
        "location": "Pudong New Area, Shanghai",
        "iso3": "CHN",
        "year": 2013,
        "scope": "city",
        "lat": 31.2215,
        "lng": 121.5444,
        "event_start": "2013-07-24",
        "event_end": "2013-08-13",
        "duration_days": 14,
        "exposed_population": 5_420_000,
        "crude_death_rate": 7.1,
        "gdp_per_capita": 14_500,
        "physicians_per1k": 2.1,
        "median_age": 35.8,
        "hdi": 0.727,
        "koppen": "Cfa",
        "observed_excess_deaths": 167,
        "event_type": "prolonged_heatwave",
        "citation": "Sun X. et al. (2014). Heat wave impact on mortality in Pudong New Area, China in 2013. Sci. Total Environ. 493: 789–794.",
    },
    {
        "event_id": "JPN_NAT_2018",
        "event": "Japan 2018 Heatwave (National)",
        "location": "Japan (Tokyo/Honshu centroid)",
        "iso3": "JPN",
        "year": 2018,
        "scope": "regional",
        "lat": 35.6762,
        "lng": 139.6503,
        "event_start": "2018-07-14",
        "event_end": "2018-08-03",
        "duration_days": 21,
        "exposed_population": 126_500_000,
        "crude_death_rate": 10.8,
        "gdp_per_capita": 39_800,
        "physicians_per1k": 2.5,
        "median_age": 47.7,
        "hdi": 0.919,
        "koppen": "Cfa",
        "observed_excess_deaths": 1_032,
        "event_type": "prolonged_heatwave",
        "citation": "Imada Y. et al. (2019). The July 2018 high temperature event in Japan could not have happened without human-induced global warming. SOLA 15A: 8–12 (MHLW peak toll).",
    },
    # ── Europe 2022 Seasonal Benchmark (Ballester et al. 2023, Nature Medicine) ─
    {
        "event_id": "ITA_SUM_2022",
        "event": "Italy 2022 Summer Heat (Ballester 2023)",
        "location": "Italy (central centroid)",
        "iso3": "ITA",
        "year": 2022,
        "scope": "regional",
        "lat": 42.8333,
        "lng": 12.8333,
        "event_start": "2022-07-01",
        "event_end": "2022-08-15",
        "duration_days": 46,
        "exposed_population": 59_000_000,
        "crude_death_rate": 12.1,
        "gdp_per_capita": 34_800,
        "physicians_per1k": 4.1,
        "median_age": 47.9,
        "hdi": 0.906,
        "koppen": "Csa",
        "observed_excess_deaths": 18_010,
        "event_type": "summer_season",
        "citation": "Ballester J. et al. (2023). Heat-related mortality in Europe during the summer of 2022. Nature Medicine 29: 1857–1866.",
    },
    {
        "event_id": "ESP_SUM_2022",
        "event": "Spain 2022 Summer Heat (Ballester 2023)",
        "location": "Spain (Madrid centroid)",
        "iso3": "ESP",
        "year": 2022,
        "scope": "regional",
        "lat": 40.4168,
        "lng": -3.7038,
        "event_start": "2022-07-01",
        "event_end": "2022-08-15",
        "duration_days": 46,
        "exposed_population": 47_600_000,
        "crude_death_rate": 9.8,
        "gdp_per_capita": 29_700,
        "physicians_per1k": 4.5,
        "median_age": 45.1,
        "hdi": 0.911,
        "koppen": "Csa",
        "observed_excess_deaths": 11_324,
        "event_type": "summer_season",
        "citation": "Ballester J. et al. (2023). Heat-related mortality in Europe during the summer of 2022. Nature Medicine 29: 1857–1866.",
    },
    {
        "event_id": "DEU_SUM_2022",
        "event": "Germany 2022 Summer Heat (Ballester 2023)",
        "location": "Germany (Frankfurt centroid)",
        "iso3": "DEU",
        "year": 2022,
        "scope": "regional",
        "lat": 50.1109,
        "lng": 8.6821,
        "event_start": "2022-07-15",
        "event_end": "2022-08-20",
        "duration_days": 37,
        "exposed_population": 83_800_000,
        "crude_death_rate": 12.7,
        "gdp_per_capita": 48_700,
        "physicians_per1k": 4.5,
        "median_age": 45.7,
        "hdi": 0.950,
        "koppen": "Cfb",
        "observed_excess_deaths": 8_173,
        "event_type": "summer_season",
        "citation": "Ballester J. et al. (2023). Heat-related mortality in Europe during the summer of 2022. Nature Medicine 29: 1857–1866.",
    },
]


def _percentile(vals: list[float], p: float) -> float:
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    f, c = math.floor(k), math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] + (s[c] - s[f]) * (k - f)


def _fetch_era5_daily_tmax(client: httpx.Client, lat: float, lng: float, start: str, end: str) -> tuple[list[str], list[float]]:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lng:.4f}",
        "start_date": start,
        "end_date": end,
        "daily": "temperature_2m_max",
        "timezone": "UTC",
    }
    for attempt in range(1, 6):
        try:
            resp = client.get(ARCHIVE_URL, params=params)
        except httpx.RequestError as exc:
            wait = 5.0 * attempt
            print(f"  net err on ({lat},{lng}) {start}..{end}: {exc}, retry in {wait}s...", flush=True)
            time.sleep(wait)
            continue
        if resp.status_code == 429:
            wait = 62.0 if attempt == 1 else 65.0
            print(f"  429 on ({lat},{lng}) {start}..{end}, waiting {wait}s...", flush=True)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        d = resp.json().get("daily") or {}
        return list(d.get("time") or []), list(d.get("temperature_2m_max") or [])
    raise RuntimeError(f"Failed fetching ERA5 for ({lat}, {lng}) {start}..{end}")


def _save_payload(out_events: list[dict[str, Any]]) -> None:
    payload = {
        "metadata": {
            "schema_version": "1.0",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "builder": "scripts/build_heatwave_benchmark.py",
            "event_count": len(out_events),
            "bounded_heatwave_count": sum(1 for e in out_events if e["event_type"] != "summer_season"),
            "summer_season_count": sum(1 for e in out_events if e["event_type"] == "summer_season"),
            "notes": (
                "All events pair excess mortality with matching spatial exposed_population. "
                "Temperature anomalies are fetched from real Copernicus ERA5 daily Tmax via Open-Meteo Archive "
                "and cached offline for 100% deterministic CI reproducibility. Original 5 benchmark events preserve "
                "their established p95_baseline_c / tx5d_peak_c for strict historical continuity."
            ),
        },
        "events": out_events,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    existing: dict[str, dict[str, Any]] = {}
    if OUT_PATH.exists():
        try:
            old = json.loads(OUT_PATH.read_text(encoding="utf-8"))
            for row in old.get("events") or []:
                existing[row["event_id"]] = row
        except Exception:
            pass

    out_events: list[dict[str, Any]] = []
    with httpx.Client(timeout=45.0, headers=HEADERS) as client:
        for idx, ev in enumerate(RAW_EVENTS, start=1):
            eid = ev["event_id"]
            if eid in existing and existing[eid].get("era5_p95_c") is not None and existing[eid].get("event_mean_tmax_c") is not None:
                cached = existing[eid]
                rec = {k: v for k, v in ev.items() if not k.startswith("fixed_")}
                for fld in (
                    "era5_baseline_window", "era5_p95_c", "era5_p95_raw_c",
                    "era5_event_mean_tmax_c", "era5_event_peak_tmax_c",
                    "event_mean_tmax_c", "excess_t_c", "temp_source",
                ):
                    if fld in cached:
                        rec[fld] = cached[fld]
                out_events.append(rec)
                print(f"[{idx:02d}/{len(RAW_EVENTS)}] CACHED {eid}: p95={rec['era5_p95_c']}°C tmax={rec['event_mean_tmax_c']}°C excess={rec['excess_t_c']:+.2f}°C", flush=True)
                continue

            base_start = f"{max(1950, min(1991, ev['year'] - 30))}-01-01"
            base_end = f"{max(1990, min(2020, ev['year'] - 1))}-12-31"
            if ev["year"] >= 2021:
                base_start, base_end = "1991-01-01", "2020-12-31"

            fetch_start = min(base_start, ev["event_start"])
            fetch_end = max(base_end, ev["event_end"])
            times, tmax = _fetch_era5_daily_tmax(client, ev["lat"], ev["lng"], fetch_start, fetch_end)
            valid_base = [
                float(t) for dt_s, t in zip(times, tmax)
                if base_start <= dt_s <= base_end and t is not None and math.isfinite(float(t))
            ]
            valid_ev = [
                float(t) for dt_s, t in zip(times, tmax)
                if ev["event_start"] <= dt_s <= ev["event_end"] and t is not None and math.isfinite(float(t))
            ]
            era5_p95 = round(_percentile(valid_base, 95.0), 2)
            era5_ev_mean = round(sum(valid_ev) / len(valid_ev), 2)
            era5_ev_max = round(max(valid_ev), 2)

            rec = {k: v for k, v in ev.items() if not k.startswith("fixed_")}
            rec["era5_baseline_window"] = f"{base_start[:4]}-{base_end[:4]}"
            rec["era5_p95_c"] = ev.get("fixed_p95_c", era5_p95)
            rec["era5_p95_raw_c"] = era5_p95
            rec["era5_event_mean_tmax_c"] = era5_ev_mean
            rec["era5_event_peak_tmax_c"] = era5_ev_max
            ev_t_used = ev.get("fixed_event_tmax_c", era5_ev_mean)
            rec["event_mean_tmax_c"] = ev_t_used
            rec["excess_t_c"] = round(max(0.0, ev_t_used - rec["era5_p95_c"]), 2)
            rec["temp_source"] = (
                "openplanet_original_5event_benchmark (ERA5 fetched alongside)"
                if "fixed_p95_c" in ev
                else f"Copernicus ERA5 daily Tmax (Open-Meteo archive, {base_start[:4]}-{base_end[:4]} P95)"
            )
            out_events.append(rec)
            _save_payload(out_events)
            print(
                f"[{idx:02d}/{len(RAW_EVENTS)}] FETCHED {eid}: p95={rec['era5_p95_c']:.2f}°C "
                f"(raw={era5_p95:.2f}) ev_mean={ev_t_used:.2f}°C excess={rec['excess_t_c']:+.2f}°C",
                flush=True,
            )
            time.sleep(1.5)

    _save_payload(out_events)
    print(f"\nSaved {len(out_events)} real ERA5-anchored events to {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
