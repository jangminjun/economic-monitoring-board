"""미국 연준 FRED 시계열. 인증키 없이 fredgraph.csv 로 받는다.

FRED_API_KEY 가 있으면 공식 API를 쓴다 (더 빠르고 안정적).
"""
from __future__ import annotations

import io
import os

import pandas as pd
import requests

from . import cache

CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
API_URL = "https://api.stlouisfed.org/fred/series/observations"

# key -> (FRED 시리즈 ID, 이름)
SERIES = {
    "us_t10y3m": ("T10Y3M", "미국 장단기 금리차 (10년 − 3개월)"),
    "us_gs10": ("GS10", "미국 국채 10년 금리 (월평균)"),
    "us_cpi": ("CPIAUCSL", "미국 소비자물가지수 (CPI, 계절조정)"),
    # FRED는 ICE 데이터 정책 때문에 최근 3년치만 제공한다
    "us_hy_oas": ("BAMLH0A0HYM2", "미국 하이일드 신용스프레드 (ICE BofA OAS)"),
}


def parse_csv(text: str, series_id: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(text))
    date_col = df.columns[0]  # observation_date 또는 DATE
    values = pd.to_numeric(df[series_id], errors="coerce")  # 휴일은 '.' → NaN
    return pd.Series(values.to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(df[date_col])), name=series_id).dropna()


def fetch(series_id: str, start: str = "1990-01-01", session=requests) -> pd.Series:
    key = (os.environ.get("FRED_API_KEY") or "").strip()
    if key:
        resp = session.get(API_URL, params={"series_id": series_id, "api_key": key, "file_type": "json",
                                            "observation_start": start}, timeout=30)
        resp.raise_for_status()
        obs = pd.DataFrame(resp.json()["observations"])
        values = pd.to_numeric(obs["value"], errors="coerce")
        return pd.Series(values.to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(obs["date"])), name=series_id).dropna()
    resp = session.get(CSV_URL, params={"id": series_id, "cosd": start}, timeout=60)
    resp.raise_for_status()
    return parse_csv(resp.text, series_id)


def load(key: str, max_age_hours: float = 6, force: bool = False):
    series_id, name = SERIES[key]
    return cache.load(key, name, lambda: fetch(series_id), max_age_hours, force)
