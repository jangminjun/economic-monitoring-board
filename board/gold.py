"""금 적정가: 미국 CPI, 달러 인덱스, 미 10년물 금리로 추정한 금값과 괴리율.

ln 금 = a + b·ln CPI + c·ln 달러 + d·10년물 금리(%) 를 두 가지 계수로 계산한다.
- 영상식: 김영익 교수 영상의 회귀 계수 (2000.1~2026.12.24 데이터로 추정돼 사후 편향이 있다)
  출처: 「금과 S&P500의 흐름이 달라지고 있습니다」, 김영익의 경제스쿨, 2026-12-29, https://www.youtube.com/watch?v=yckNMy52ybo
- 고정 OLS: 2000~2023년 월평균으로만 추정한 계수 (2024년 이후만 사후 편향이 없다)
2000~2026 월별 자료 점검에서 공적분 검정을 통과하지 못했다(p=0.55). 참고 지표이며 매매 신호가 아니다.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

VIDEO = {"const": -6.93, "ln_cpi": 3.73, "ln_dxy": -1.38, "us10y": -0.06}
TRAIN_END = "2023-12-31"
INPUTS = ["ln_cpi", "ln_dxy", "us10y"]
CPI_CARRY_MONTHS = 2  # 이번 달 CPI가 아직 안 나왔으면 직전 값을 이만큼까지 쓴다

# 배지: 괴리율(%)이 이 값 이하이면 해당 이름
BADGES = [(-10, "저평가"), (10, "중립"), (20, "다소 고평가"), (np.inf, "고평가")]


def badge(gap_pct: float) -> str:
    return next(name for limit, name in BADGES if gap_pct <= limit)


def to_month(daily: pd.Series) -> pd.Series:
    """일간 → 월평균 (월초 날짜). 진행 중인 달은 지금까지의 평균."""
    return daily.groupby(daily.index.to_period("M").to_timestamp()).mean()


def monthly_frame(gold: pd.Series, dxy: pd.Series, us10y: pd.Series, cpi: pd.Series,
                  sp500: pd.Series | None = None) -> pd.DataFrame:
    """월평균 시세와 CPI를 합친다. CPI 내부 결측은 보간, 최근 미발표 달은 직전 값(최대 2개월)."""
    m = pd.DataFrame({"gold": to_month(gold), "dxy": to_month(dxy), "us10y": to_month(us10y)}).dropna()
    if sp500 is not None:
        m["sp500"] = to_month(sp500)
    c = cpi.copy()
    c.index = c.index.to_period("M").to_timestamp()
    c = c.reindex(c.index.union(m.index))
    m["cpi_provisional"] = c.reindex(m.index).isna()
    m["cpi"] = c.interpolate(limit_area="inside").ffill(limit=CPI_CARRY_MONTHS).reindex(m.index)
    m = m.dropna(subset=["cpi"])
    m["ln_cpi"], m["ln_dxy"] = np.log(m["cpi"]), np.log(m["dxy"])
    if "sp500" in m:
        m["gold_to_sp500"] = m["gold"] / m["sp500"]
    return m


def fit_ols(m: pd.DataFrame, end: str = TRAIN_END) -> dict:
    """ln 금을 CPI·달러·금리에 회귀 (end 이전 월만)."""
    t = m[m.index <= end]
    if len(t) < 24:
        raise ValueError("학습 기간이 너무 짧습니다")
    X = np.column_stack([np.ones(len(t)), t[INPUTS].to_numpy()])
    coef, *_ = np.linalg.lstsq(X, np.log(t["gold"].to_numpy()), rcond=None)
    return dict(zip(["const", *INPUTS], coef))


def fair(x: pd.DataFrame | dict, params: dict):
    return np.exp(params["const"] + sum(params[k] * x[k] for k in INPUTS))


def add_fair(m: pd.DataFrame, ols: dict) -> pd.DataFrame:
    m = m.copy()
    m["fair_video"], m["fair_ols"] = fair(m, VIDEO), fair(m, ols)
    m["fair_low"] = m[["fair_video", "fair_ols"]].min(axis=1)
    m["fair_high"] = m[["fair_video", "fair_ols"]].max(axis=1)
    m["gap_video"] = (m["gold"] / m["fair_video"] - 1) * 100
    m["gap_ols"] = (m["gold"] / m["fair_ols"] - 1) * 100
    return m


def sensitivity(params: dict) -> dict:
    """입력 하나가 바뀔 때 적정가 변화율 (%)."""
    return {
        "달러 인덱스 5% 하락": (np.exp(params["ln_dxy"] * np.log(0.95)) - 1) * 100,
        "10년물 금리 1%p 하락": (np.exp(-params["us10y"]) - 1) * 100,
        "CPI 1% 상승": (np.exp(params["ln_cpi"] * np.log(1.01)) - 1) * 100,
    }


@dataclass
class Spot:
    """마지막 거래일 종가 기준 요약 (차트와 표는 월평균)."""
    asof: pd.Timestamp
    gold: float
    dxy: float
    us10y: float
    cpi: float
    cpi_asof: pd.Timestamp       # 실제 발표된 마지막 CPI 달
    cpi_carried: bool            # 이번 달 CPI 미발표라 직전 값을 쓰는지
    fair_video: float
    fair_ols: float
    prev: pd.Series              # 전월 평균

    @property
    def gap_video(self) -> float:
        return (self.gold / self.fair_video - 1) * 100

    @property
    def gap_ols(self) -> float:
        return (self.gold / self.fair_ols - 1) * 100


def spot(m: pd.DataFrame, gold: pd.Series, dxy: pd.Series, us10y: pd.Series, cpi: pd.Series, ols: dict) -> Spot:
    daily = pd.DataFrame({"gold": gold, "dxy": dxy, "us10y": us10y}).dropna()
    asof = daily.index[-1]
    row = daily.iloc[-1]
    month = asof.to_period("M").to_timestamp()
    last = m.loc[month] if month in m.index else m.iloc[-1]
    x = {"ln_cpi": np.log(last["cpi"]), "ln_dxy": np.log(row["dxy"]), "us10y": row["us10y"]}
    before = m[m.index < month]
    return Spot(asof, float(row["gold"]), float(row["dxy"]), float(row["us10y"]), float(last["cpi"]),
                cpi.index[-1], bool(last["cpi_provisional"]), float(fair(x, VIDEO)), float(fair(x, ols)),
                before.iloc[-1] if len(before) else last)
