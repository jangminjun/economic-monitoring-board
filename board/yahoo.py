"""Yahoo Finance 월간 종가 (인증키 없음). FRED의 S&P500은 최근 10년치뿐이라 이걸 쓴다."""
from __future__ import annotations

import time

import pandas as pd
import requests

from . import cache

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

# key -> (Yahoo 심볼, 이름, 거래소 시간대)
# 월봉 타임스탬프는 거래소 현지 시각 자정이라, 다른 시간대로 바꾸면 전달 말일로 밀린다.
SERIES = {
    "sp500": ("^GSPC", "S&P500 월말 종가", "America/New_York"),
    "kospi_yahoo": ("^KS11", "코스피 (Yahoo, 이번 달 반영용)", "Asia/Seoul"),
}


def parse_chart(body: dict, tz: str = "America/New_York") -> pd.Series:
    """월봉 응답 → 월초 날짜 인덱스의 종가. 진행 중인 달은 마지막 가격을 쓴다."""
    r = body["chart"]["result"][0]
    ts = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(tz)
    close = pd.Series(r["indicators"]["quote"][0]["close"], index=ts.tz_localize(None), dtype=float).dropna()
    # 월봉 뒤에 '오늘' 시점 행이 하나 더 붙어 오므로 같은 달은 마지막 값만 남김
    month = close.index.to_period("M").to_timestamp()
    return close.groupby(month).last()


def fetch(symbol: str, start: str = "2000-01-01", tz: str = "America/New_York", session=requests) -> pd.Series:
    params = {"period1": int(pd.Timestamp(start).timestamp()), "period2": int(time.time()) + 86400, "interval": "1mo"}
    resp = session.get(URL.format(symbol=symbol), params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    resp.raise_for_status()
    return parse_chart(resp.json(), tz)


def load(key: str, max_age_hours: float = 6, force: bool = False):
    symbol, name, tz = SERIES[key]
    return cache.load(key, name, lambda: fetch(symbol, tz=tz), max_age_hours, force)
