"""Yahoo Finance 종가 (인증키 없음). FRED의 S&P500은 최근 10년치뿐이라 이걸 쓴다."""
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

# 일간 종가 (금 적정가용). key -> (Yahoo 심볼, 이름). 모두 뉴욕 시간 기준
DAILY = {
    "gold": ("GC=F", "금 선물 (일간 종가)"),
    "dxy": ("DX-Y.NYB", "달러 인덱스 (일간)"),
    "us10y": ("^TNX", "미국 국채 10년 (일간, Yahoo)"),
    "sp500_daily": ("^GSPC", "S&P500 (일간)"),
}
NY = "America/New_York"
CLOSE_HOUR = 17  # 뉴욕 17시 전에는 오늘 값이 장중 가격이라 쓰지 않는다


def parse_chart(body: dict, tz: str = "America/New_York") -> pd.Series:
    """월봉 응답 → 월초 날짜 인덱스의 종가. 진행 중인 달은 마지막 가격을 쓴다."""
    r = body["chart"]["result"][0]
    ts = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(tz)
    close = pd.Series(r["indicators"]["quote"][0]["close"], index=ts.tz_localize(None), dtype=float).dropna()
    # 월봉 뒤에 '오늘' 시점 행이 하나 더 붙어 오므로 같은 달은 마지막 값만 남김
    month = close.index.to_period("M").to_timestamp()
    return close.groupby(month).last()


def parse_daily(body: dict, now: pd.Timestamp | None = None) -> pd.Series:
    """일봉 응답 → 날짜(뉴욕) 인덱스의 종가. 아직 마감 전인 오늘 값은 뺀다."""
    r = body["chart"]["result"][0]
    ts = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(NY)
    close = pd.Series(r["indicators"]["quote"][0]["close"], index=ts.tz_localize(None).normalize(), dtype=float).dropna()
    close = close.groupby(level=0).last()
    now = now if now is not None else pd.Timestamp.now(tz=NY).tz_localize(None)
    cutoff = now.normalize() + pd.Timedelta(days=1 if now.hour >= CLOSE_HOUR else 0)
    return close[close.index < cutoff]


def _get(symbol: str, start: str, interval: str, session) -> dict:
    params = {"period1": int(pd.Timestamp(start).timestamp()), "period2": int(time.time()) + 86400, "interval": interval}
    resp = session.get(URL.format(symbol=symbol), params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def fetch(symbol: str, start: str = "2000-01-01", tz: str = "America/New_York", session=requests) -> pd.Series:
    return parse_chart(_get(symbol, start, "1mo", session), tz)


def fetch_daily(symbol: str, start: str = "2000-01-01", session=requests) -> pd.Series:
    return parse_daily(_get(symbol, start, "1d", session))


def load(key: str, max_age_hours: float = 6, force: bool = False):
    symbol, name, tz = SERIES[key]
    return cache.load(key, name, lambda: fetch(symbol, tz=tz), max_age_hours, force)


def load_daily(key: str, max_age_hours: float = 6, force: bool = False):
    symbol, name = DAILY[key]
    return cache.load(key, name, lambda: fetch_daily(symbol), max_age_hours, force)
