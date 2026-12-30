"""지표 가공과 모델 계산. 화면과 분리해 두어 테스트할 수 있게 한다."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd



def to_month(s: pd.Series) -> pd.Series:
    """일별 시계열을 월평균으로. 인덱스는 그 달 1일."""
    return s.resample("MS").mean().dropna()


def to_quarter(s: pd.Series) -> pd.Series:
    return s.resample("QS").mean().dropna()


# ---------- 0. 선행지수 순환변동치 ----------
def streak(s: pd.Series) -> int:
    """마지막 값까지 연속 상승(+n) 또는 연속 하락(-n) 개월 수."""
    diff = s.diff().dropna()
    if diff.empty or diff.iloc[-1] == 0:
        return 0
    sign = np.sign(diff.iloc[-1])
    n = 0
    for d in reversed(diff.to_numpy()):
        if np.sign(d) != sign:
            break
        n += 1
    return int(sign * n)


# ---------- 17. 재고율지수 ----------
def inventory_ratio(inventory: pd.Series, shipment: pd.Series) -> pd.Series:
    """재고율지수 = 재고지수 / 출하지수 × 100 (둘 다 계절조정)."""
    return (inventory / shipment * 100).dropna().rename("inv_ratio")


# ---------- 2. 장단기 금리차 ----------
@dataclass
class Spread:
    daily: pd.Series
    monthly: pd.Series
    last_date: pd.Timestamp   # 마지막 달 평균이 며칠까지 기준인지


def spread(ktb10: pd.Series, ktb1: pd.Series) -> Spread:
    daily = (ktb10 - ktb1).dropna().rename("spread")
    return Spread(daily=daily, monthly=to_month(daily), last_date=daily.index.max())


def lead_correlation(leader: pd.Series, target: pd.Series, lags, since: str | None = None) -> pd.DataFrame:
    """leader를 lag 기간만큼 앞당겼을 때 target과의 상관계수.

    lag=k 는 leader(t-k)와 target(t)를 비교한다. 두 시계열은 같은 주기여야 한다.
    """
    rows = []
    for k in lags:
        df = pd.concat([leader.shift(k, freq=_freq(leader)), target], axis=1, join="inner").dropna()
        if since is not None:
            df = df[df.index >= since]
        corr = df.iloc[:, 0].corr(df.iloc[:, 1]) if len(df) > 2 else np.nan
        rows.append({"lag": k, "corr": corr, "n": len(df)})
    return pd.DataFrame(rows)


def _freq(s: pd.Series) -> str:
    """월간(MS) 또는 분기(QS). 간격의 중앙값으로 판단한다."""
    step = pd.Series(s.index).diff().median()
    return "QS" if step > pd.Timedelta(days=80) else "MS"


# ---------- 8. 시장금리 vs 기준금리 ----------
def exp_trend(s: pd.Series, extend_months: int = 0) -> pd.Series:
    """ln(y) = c + g·t 로 지수 추세선을 맞추고, extend_months 만큼 앞으로 늘린다."""
    s = s[s > 0].dropna()
    t0 = s.index[0]
    months = lambda idx: (idx.year - t0.year) * 12 + (idx.month - t0.month)
    g, c = np.polyfit(months(s.index), np.log(s.to_numpy()), 1)
    idx = pd.date_range(t0, s.index[-1] + pd.DateOffset(months=extend_months), freq="MS")
    return pd.Series(np.exp(c + g * months(idx)), index=idx, name="trend")


def level_comparison(market: pd.Series, base: pd.Series, start: str, end: str) -> dict:
    df = pd.concat([market, base], axis=1, join="inner").dropna()
    df = df[(df.index >= start) & (df.index <= end)]
    m, b = df.iloc[:, 0].mean(), df.iloc[:, 1].mean()
    return {"market": m, "base": b, "diff": m - b, "ratio": m / b, "n": len(df)}


# ---------- 9. 금리와 주가 ----------
def inverse_rate(rate: pd.Series) -> pd.Series:
    """금리 역수 × 100. 금리가 내리면 오르므로 주가와 같은 방향으로 겹쳐 볼 수 있다."""
    r = rate[rate > 0]
    return (100 / r).rename("inverse_rate")


# ---------- 3. 뉴스심리지수 ----------
def nsi_ma3(nsi_daily: pd.Series) -> pd.Series:
    return to_month(nsi_daily).rolling(3).mean().dropna().rename("nsi_ma3")


def zscore(s: pd.Series) -> pd.Series:
    return (s - s.mean()) / s.std()


def divergence(a: pd.Series, b: pd.Series) -> pd.Series:
    """두 시계열의 전월 대비 방향이 서로 반대인 달 = True."""
    df = pd.concat([a.diff(), b.diff()], axis=1, join="inner").dropna()
    return (np.sign(df.iloc[:, 0]) * np.sign(df.iloc[:, 1]) < 0).rename("diverge")


# ---------- 4. 적정 코스피 ----------
def fair_kospi(daily_export: pd.Series, scale: float, b: float) -> pd.Series:
    """K̂ = scale × E^b  (scale, b 는 fit_loglog 로 실제 데이터에서 추정)"""
    return (scale * daily_export.astype(float) ** b).rename("fair")


def gap(kospi: pd.Series, fair: pd.Series) -> pd.Series:
    """G = K / K̂ − 1"""
    df = pd.concat([kospi, fair], axis=1, join="inner").dropna()
    return (df.iloc[:, 0] / df.iloc[:, 1] - 1).rename("gap")


@dataclass
class OlsResult:
    a: float
    b: float
    r2: float
    n: int
    resid_std: float

    @property
    def scale(self) -> float:
        return float(np.exp(self.a))


def fit_loglog(kospi: pd.Series, daily_export: pd.Series) -> OlsResult:
    """ln K = a + b ln E 를 최소제곱법으로 추정한다."""
    df = pd.concat([kospi, daily_export], axis=1, join="inner").dropna()
    df = df[(df > 0).all(axis=1)]
    if len(df) < 3:
        raise ValueError("회귀에 쓸 데이터가 3개월 미만입니다")
    y = np.log(df.iloc[:, 0].to_numpy())
    x = np.log(df.iloc[:, 1].to_numpy())
    b, a = np.polyfit(x, y, 1)
    resid = y - (a + b * x)
    r2 = 1 - resid.var() / y.var()
    gaps = np.exp(resid) - 1
    return OlsResult(a=float(a), b=float(b), r2=float(r2), n=len(df), resid_std=float(gaps.std(ddof=1)))


# ---------- 11~14. OECD 선행지수, 수출 증가율, HP 추세, 시가총액 비율 ----------
def extend_with(base: pd.Series, recent: pd.Series | None) -> pd.Series:
    """base 의 마지막 달 뒤로 recent 의 값을 이어 붙인다 (예: ECOS 월말 코스피 + 이번 달 Yahoo 가격)."""
    if recent is None or recent.empty or base.empty:
        return base
    return pd.concat([base, recent[recent.index > base.index[-1]]]).rename(base.name)


def hp_filter(s: pd.Series, lam: float) -> pd.Series:
    """Hodrick-Prescott 필터 추세. (I + λ D'D) τ = y 를 푼다 (D 는 2차 차분 행렬)."""
    s = s.dropna()
    n = len(s)
    if n < 4:
        return s.rename("trend")
    d = np.diff(np.eye(n), 2, axis=0)
    trend = np.linalg.solve(np.eye(n) + lam * d.T @ d, s.to_numpy(dtype=float))
    return pd.Series(trend, index=s.index, name="trend")


def trend_gap(s: pd.Series, lam: float) -> pd.DataFrame:
    """추세 이탈률 = 실제 / HP 추세 − 1. 열: close, trend, gap."""
    trend = hp_filter(s, lam)
    df = pd.DataFrame({"close": s.dropna(), "trend": trend})
    df["gap"] = df["close"] / df["trend"] - 1
    return df


def yoy_ma3(total: pd.Series) -> pd.Series:
    """월간 시계열(수출액, 생산지수 등) 전년동월비(%)의 3개월 이동평균."""
    return (total.pct_change(12, fill_method=None) * 100).rolling(3).mean().dropna().rename("yoy_ma3")


def cap_to_m2(cap_k: pd.Series, m2_bn: pd.Series) -> pd.Series:
    """코스피 시가총액(천 원) / 구M2(십억 원) × 100 (%)."""
    df = pd.concat([cap_k / 1e6, m2_bn], axis=1, join="inner").dropna()
    return (df.iloc[:, 0] / df.iloc[:, 1] * 100).rename("cap_m2")


def buffett(cap_k: pd.Series, gdp_q_bn: pd.Series) -> pd.Series:
    """코스피 시가총액(천 원) / 최근 4개 분기 명목 GDP 합(십억 원) × 100 (%).

    각 달에는 그때까지 나온 가장 최근 4분기 합을 쓴다 (GDP 발표 이후 달은 마지막 값을 이어 씀).
    """
    gdp4 = gdp_q_bn.sort_index().rolling(4).sum().dropna()
    if gdp4.empty:
        return pd.Series(dtype=float, name="buffett")
    cap = cap_k[cap_k.index >= gdp4.index[0]] / 1e6
    g = gdp4.reindex(cap.index.union(gdp4.index)).ffill().reindex(cap.index)
    return (cap / g * 100).dropna().rename("buffett")


def estimate_latest(ratio: pd.Series, kospi: pd.Series) -> tuple[pd.Series, pd.Timestamp | None]:
    """비율의 마지막 달 이후 코스피가 있으면, 코스피 변화율만큼 움직였다고 보고 추정치를 붙인다.

    분모(M2·GDP)는 마지막 값 그대로 둔다. (추정을 붙인 시계열, 추정 시점 또는 None)
    """
    if ratio.empty or kospi.empty or kospi.index[-1] <= ratio.index[-1] or ratio.index[-1] not in kospi.index:
        return ratio, None
    t0, t1 = ratio.index[-1], kospi.index[-1]
    est = ratio.iloc[-1] * kospi.loc[t1] / kospi.loc[t0]
    return pd.concat([ratio, pd.Series([est], index=[t1])]).rename(ratio.name), t1


def long_average(s: pd.Series, since: str) -> float:
    """since 부터 마지막 관측치가 속한 해의 전년 말까지 평균 ('2005년 이후 작년까지 평균')."""
    end = f"{s.index[-1].year - 1}-12-31"
    part = s[(s.index >= since) & (s.index <= end)]
    return float(part.mean()) if not part.empty else float(s.mean())
