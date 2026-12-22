"""한국은행 ECOS Open API 클라이언트."""
from __future__ import annotations

import os
from datetime import date

import pandas as pd
import requests

from . import cache
from .config import EcosSeries

BASE = "https://ecos.bok.or.kr/api/StatisticSearch"
PAGE = 10_000


class EcosError(RuntimeError):
    pass


def api_key() -> str | None:
    return (os.environ.get("ECOS_API_KEY") or "").strip() or None


def _end_of(cycle: str, today: date) -> str:
    if cycle == "D":
        return today.strftime("%Y%m%d")
    if cycle == "M":
        return today.strftime("%Y%m")
    if cycle == "Q":
        return f"{today.year}Q{(today.month - 1) // 3 + 1}"
    raise ValueError(cycle)


def parse_time(cycle: str, values: pd.Series) -> pd.DatetimeIndex:
    if cycle == "D":
        return pd.DatetimeIndex(pd.to_datetime(values, format="%Y%m%d"))
    if cycle == "M":
        return pd.DatetimeIndex(pd.to_datetime(values, format="%Y%m"))
    if cycle == "Q":
        return pd.PeriodIndex(values.str.replace("Q", "-Q"), freq="Q").to_timestamp()
    raise ValueError(cycle)


def fetch(series: EcosSeries, key: str, today: date | None = None, session=requests) -> pd.Series:
    """ECOS에서 시계열 전체를 받아 날짜 인덱스 Series로 돌려준다."""
    end = _end_of(series.cycle, today or date.today())
    page = 10 if key == "sample" else PAGE  # sample 키는 10건까지만 허용
    rows: list[dict] = []
    start_row = 1
    while True:
        url = (f"{BASE}/{key}/json/kr/{start_row}/{start_row + page - 1}/"
               f"{series.stat_code}/{series.cycle}/{series.start}/{end}/{series.item_code}")
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        if "StatisticSearch" not in body:
            result = body.get("RESULT", {})
            if result.get("CODE") == "INFO-200" and rows:  # 더 이상 데이터 없음
                break
            raise EcosError(f"{result.get('CODE')} {result.get('MESSAGE')}")
        block = body["StatisticSearch"]
        rows += block["row"]
        if key == "sample" or len(rows) >= int(block["list_total_count"]):
            break
        start_row += page

    df = pd.DataFrame(rows)
    values = pd.to_numeric(df["DATA_VALUE"], errors="coerce")
    out = pd.Series(values.to_numpy(), index=parse_time(series.cycle, df["TIME"]), name=series.key)
    return out.dropna().sort_index()


def load(series: EcosSeries, max_age_hours: float = 6, force: bool = False):
    key = api_key()
    fetcher = (lambda: fetch(series, key)) if key else None
    # 샘플 키는 10건뿐이라 캐시를 덮어쓰지 않음
    return cache.load(series.key, series.name, fetcher, max_age_hours, force, persist=key != "sample")
