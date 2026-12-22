"""시계열을 data/cache/<key>.csv 에 저장해 두고, 오래되면 다시 받는다."""
from __future__ import annotations

import os
import time
from typing import Callable

import pandas as pd

from .config import CACHE_DIR


def path_of(key: str):
    return CACHE_DIR / f"{key}.csv"


def read(key: str) -> pd.Series | None:
    path = path_of(key)
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=["date"])
    return pd.Series(df["value"].to_numpy(), index=pd.DatetimeIndex(df["date"]), name=key)


def write(key: str, s: pd.Series) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path_of(key).with_suffix(".tmp")
    s.rename("value").rename_axis("date").to_csv(tmp)
    os.replace(tmp, path_of(key))


def age_hours(key: str) -> float | None:
    path = path_of(key)
    return (time.time() - path.stat().st_mtime) / 3600 if path.exists() else None


def load(key: str, name: str, fetcher: Callable[[], pd.Series] | None,
         max_age_hours: float = 6, force: bool = False, persist: bool = True) -> tuple[pd.Series | None, str | None]:
    """(데이터, 오류 메시지). fetcher가 None이면(인증키 없음 등) 캐시만 쓴다.

    받기에 실패하면 남아 있는 캐시를 그대로 돌려준다.
    """
    cached = read(key)
    age = age_hours(key)
    if cached is not None and not force and age is not None and age < max_age_hours:
        return cached, None
    if fetcher is None:
        return cached, None if cached is not None else f"{name}: 인증키가 없습니다"
    try:
        fresh = fetcher()
        if fresh.empty:
            raise ValueError("빈 응답")
        if persist:
            write(key, fresh)
        return fresh, None
    except Exception as e:  # 네트워크·응답 형식 오류 모두 캐시로 대체
        return cached, f"{name} 갱신 실패: {e}"
