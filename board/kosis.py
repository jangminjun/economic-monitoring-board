"""KOSIS 경제상황판(국가데이터처). ECOS보다 며칠 먼저 올라오는 최근 값을 인증키 없이 받는다.

화면에 들어 있는 최근 10개월 값만 읽는다. 전체 시계열은 ECOS를 쓰고, 여기 값은 그 끝을 보충하는 데만 쓴다.
"""
from __future__ import annotations

import re

import pandas as pd
import requests

from . import cache

URL = "https://kosis.kr/visual/economyBoard/economyDash.do"

# ECOS 시계열 키 -> (KOSIS 지표 번호, 이름). ECOS와 같은 계열(같은 기준, 같은 계절조정 여부)만 넣는다.
# 제조업 재고(594)·출하(593)는 원계열이라 계절조정 재고율에 쓸 수 없다.
SERIES = {
    "cli_cycle": ("641", "선행지수 순환변동치 (KOSIS)"),
    "mfg_prod": ("592", "제조업 생산지수 (KOSIS)"),
}


def parse(html: str, chart_id: str) -> pd.Series:
    tag = re.search(rf'<div[^>]*id="chartArea_{chart_id}"[^>]*>', html)
    values = tag and re.search(r'data-vlarr="([^"]*)"', tag[0])
    months = tag and re.search(r'data-wrtpnttmarr="([^"]*)"', tag[0])
    if not values or not months:
        raise ValueError(f"KOSIS 화면에서 지표 {chart_id}를 찾지 못했습니다")
    v, m = values[1].split("|"), months[1].split("|")
    if len(v) != len(m):
        raise ValueError(f"KOSIS 지표 {chart_id}의 값과 시점 개수가 다릅니다")
    idx = pd.DatetimeIndex(pd.to_datetime(m, format="%Y.%m"))
    return pd.Series(pd.to_numeric(pd.Series(v), errors="coerce").to_numpy(), index=idx, dtype=float).dropna().sort_index()


def fetch(chart_id: str, session=requests) -> pd.Series:
    resp = session.get(URL, timeout=30)
    resp.raise_for_status()
    return parse(resp.content.decode("utf-8"), chart_id)


def load(key: str, max_age_hours: float = 6, force: bool = False):
    chart_id, name = SERIES[key]
    return cache.load(f"kosis_{key}", name, lambda: fetch(chart_id), max_age_hours, force)


def update_recent(base: pd.Series | None, recent: pd.Series | None) -> pd.Series | None:
    """recent 에 더 새로운 달이 있으면 겹치는 달까지 recent 값으로 바꾼다 (발표 때 지난 달도 수정되므로)."""
    if base is None or base.empty or recent is None or recent.empty or recent.index[-1] <= base.index[-1]:
        return base
    if recent.index[0] > base.index[-1] + pd.DateOffset(months=1):  # 중간에 빈 달이 생기면 잇지 않는다
        return base
    return pd.concat([base[base.index < recent.index[0]], recent]).rename(base.name)
