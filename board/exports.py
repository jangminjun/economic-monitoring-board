"""수출 데이터 (한국은행 ECOS, 관세청 통관 기준)와 조업일수 계산."""
from __future__ import annotations

import calendar
from datetime import date

import holidays
import pandas as pd

THOUSAND_USD_PER_EOK = 100_000  # 1억 달러 = 10만 천 달러


def working_days(year: int, month: int) -> float:
    """조업일수 = 평일 × 1 + 토요일 × 0.5 (일요일·공휴일은 0)."""
    kr = holidays.KR(years=year)
    days = 0.0
    for d in range(1, calendar.monthrange(year, month)[1] + 1):
        day = date(year, month, d)
        if day in kr or day.weekday() == 6:
            continue
        days += 0.5 if day.weekday() == 5 else 1.0
    return days


def to_eok(s: pd.Series) -> pd.Series:
    """천 달러 → 억 달러."""
    return s.astype(float) / THOUSAND_USD_PER_EOK


def build_exports(total_thousand_usd: pd.Series | None) -> pd.DataFrame:
    """월 수출액(천 달러) → total(억 달러), workdays, daily_avg(억 달러 = total ÷ 조업일수)."""
    if total_thousand_usd is None or total_thousand_usd.empty:
        return pd.DataFrame(columns=["total", "workdays", "daily_avg"])
    df = pd.DataFrame({"total": to_eok(total_thousand_usd)}).sort_index()
    df["workdays"] = [working_days(t.year, t.month) for t in df.index]
    df["daily_avg"] = df["total"] / df["workdays"]
    return df


def build_sector_exports(sectors: dict[str, pd.Series]) -> pd.DataFrame:
    """섹터 이름 → 월 수출액(천 달러) 시계열을 받아 (월, 섹터, 금액, 전년동월비, 비중) 표로 만든다."""
    frames = [pd.DataFrame({"month": s.index, "sector": name, "value": to_eok(s).values})
              for name, s in sectors.items() if s is not None and not s.empty]
    if not frames:
        return pd.DataFrame(columns=["month", "sector", "value", "yoy", "share"])
    df = pd.concat(frames, ignore_index=True).dropna(subset=["value"]).sort_values(["sector", "month"])
    prev = df.assign(month=df["month"] + pd.DateOffset(years=1))[["month", "sector", "value"]]
    df = df.merge(prev, on=["month", "sector"], how="left", suffixes=("", "_prev"))
    df["yoy"] = df["value"] / df["value_prev"] - 1
    df["share"] = df["value"] / df.groupby("month")["value"].transform("sum")
    return df.drop(columns="value_prev")
