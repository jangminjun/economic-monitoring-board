"""OECD 경기선행지수(CLI). 인증키 없이 OECD SDMX API에서 CSV로 받는다.

OECD 한국 CLI는 국가데이터처 선행지수 순환변동치보다 약 20일 먼저 발표된다.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from . import cache

URL = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,/"
       "{area}.M.LI...AA...H")  # 월간, 진폭 조정(AA), OECD 표준 방식(H)

# key -> (OECD 지역 코드, 이름)
SERIES = {
    "oecd_cli_kor": ("KOR", "OECD 한국 경기선행지수 (CLI)"),
    "oecd_cli_g20": ("G20", "OECD G20 경기선행지수 (CLI)"),
}


def parse_csv(text: str, name: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(text))
    values = pd.to_numeric(df["OBS_VALUE"], errors="coerce")
    idx = pd.DatetimeIndex(pd.to_datetime(df["TIME_PERIOD"], format="%Y-%m"))
    return pd.Series(values.to_numpy(), index=idx, name=name).dropna().sort_index()


def fetch(area: str, start: str = "2000-01", session=requests) -> pd.Series:
    resp = session.get(URL.format(area=area), params={"startPeriod": start, "format": "csvfile"}, timeout=60)
    resp.raise_for_status()
    return parse_csv(resp.text, area)


def load(key: str, max_age_hours: float = 6, force: bool = False):
    area, name = SERIES[key]
    return cache.load(key, name, lambda: fetch(area), max_age_hours, force)
