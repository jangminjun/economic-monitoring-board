"""상황판 맨 위에 띄울 경보 규칙. 각 규칙은 (수준, 메시지)를 낸다."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import analysis, gold
from .config import KIM_AVG_SINCE, KIM_CAP_M2_BUY, SPREAD_LEAD_MONTHS, US_HY_ALERT

CRITICAL, WARNING, INFO, GOOD = "critical", "warning", "info", "good"
KR, US, GOLD = "한국", "미국", "금"


@dataclass
class Signal:
    level: str
    title: str
    detail: str
    region: str = KR


def _last(s: pd.Series | None):
    return None if s is None or s.empty else s.iloc[-1]


def evaluate(d: dict) -> list[Signal]:
    out: list[Signal] = []

    cli = d.get("cli_cycle")
    if cli is not None and len(cli) > 1:
        n = analysis.streak(cli)
        last = cli.index[-1].strftime("%Y.%m")
        if n <= -3:
            out.append(Signal(WARNING, f"선행지수 {abs(n)}개월 연속 하락", f"{last} {cli.iloc[-1]:.1f}"))
        elif n >= 3:
            out.append(Signal(GOOD, f"선행지수 {n}개월 연속 상승", f"{last} {cli.iloc[-1]:.1f}"))

    kr = d.get("kr_spread_m")
    if kr is not None and not kr.empty:
        v = kr.iloc[-1]
        if v < 0:
            out.append(Signal(CRITICAL, "한국 장단기 금리차 역전", f"{v:+.2f}%p (10년 − 1년, 월평균)"))
        elif v < 0.2:
            out.append(Signal(WARNING, "한국 장단기 금리차 0%p 근접", f"{v:+.2f}%p"))
        if len(kr) > SPREAD_LEAD_MONTHS:
            chg = v - kr.iloc[-1 - SPREAD_LEAD_MONTHS]
            if abs(chg) >= 0.1:
                direction = "하락" if chg < 0 else "상승"
                out.append(Signal(WARNING if chg < 0 else INFO,
                                  f"금리차 {SPREAD_LEAD_MONTHS}개월간 {chg:+.2f}%p → 선행지수 {direction} 가능성",
                                  f"금리차는 선행지수에 약 {SPREAD_LEAD_MONTHS}개월 앞섭니다"))

    us = d.get("us_t10y3m")
    v = _last(us)
    if v is not None and v < 0:
        out.append(Signal(CRITICAL, "미국 장단기 금리차 역전", f"{v:+.2f}%p (10년 − 3개월, {us.index[-1]:%m/%d})", US))

    credit = d.get("credit_spread")
    if credit is not None and len(credit) > 250:
        mean, std = credit.mean(), credit.std()
        v = credit.iloc[-1]
        if v > mean + std:
            out.append(Signal(WARNING, "신용스프레드 확대", f"{v:.2f}%p (장기 평균 {mean:.2f} + 1σ 초과)"))

    hy = d.get("us_hy_oas")
    v = _last(hy)
    if v is not None:
        if v >= US_HY_ALERT:
            out.append(Signal(CRITICAL, "미국 신용스프레드 경계 수준 돌파", f"{v:.2f}% (경계 {US_HY_ALERT}%)", US))
        elif v >= US_HY_ALERT - 0.5:
            out.append(Signal(WARNING, "미국 신용스프레드 경계 수준 근접", f"{v:.2f}% (경계 {US_HY_ALERT}%)", US))

    gap = d.get("kospi_gap")
    v = _last(gap)
    std = d.get("kospi_fit").resid_std if d.get("kospi_fit") is not None else None
    if v is not None and std:
        if v > std:
            out.append(Signal(WARNING, "코스피 고평가 구간", f"적정치 대비 {v:+.1%} (±{std:.1%} 초과)"))
        elif v < -std:
            out.append(Signal(GOOD, "코스피 저평가 구간", f"적정치 대비 {v:+.1%} (±{std:.1%} 초과)"))

    div = d.get("nsi_cli_diverge")
    if div is not None and not div.empty and bool(div.iloc[-1]):
        out.append(Signal(INFO, "뉴스심리지수와 선행지수 방향 엇갈림", f"{div.index[-1]:%Y.%m}"))

    out += kim_signals(d)
    out += gold_signals(d)

    order = {CRITICAL: 0, WARNING: 1, INFO: 2, GOOD: 3}
    return sorted(out, key=lambda s: order[s.level])


def kim_signals(d: dict) -> list[Signal]:
    """방향(OECD 선행지수), 수출 정점, HP 추세 이탈, 시가총액 비율."""
    out: list[Signal] = []

    oecd = d.get("oecd_cli_kor")
    if oecd is not None and len(oecd) > 2:
        n = analysis.streak(oecd)
        when = f"{oecd.index[-1]:%Y.%m} {oecd.iloc[-1]:.1f}"
        if n <= -2:
            out.append(Signal(WARNING, f"OECD 한국 선행지수 {abs(n)}개월 연속 하락 → 코스피 추세 상승 어려움",
                              f"{when}. 선행지수가 내리는 동안의 반등은 일시적일 가능성이 큽니다"))
        elif n >= 2:
            out.append(Signal(GOOD, f"OECD 한국 선행지수 {n}개월 연속 상승", when))

    ma3 = d.get("export_yoy_ma3")
    if ma3 is not None and len(ma3) > 2 and ma3.iloc[-1] < ma3.iloc[-2] and ma3.iloc[-2] > ma3.iloc[-3]:
        out.append(Signal(INFO, "수출 증가율(3개월 평균) 정점 통과 가능성",
                          f"{ma3.index[-2]:%Y.%m} {ma3.iloc[-2]:+.1f}% → {ma3.index[-1]:%Y.%m} {ma3.iloc[-1]:+.1f}%"))

    hp = d.get("kospi_hp")
    if hp is not None and len(hp) > 24:
        std, v = hp["gap"].std(), hp["gap"].iloc[-1]
        if v > std:
            out.append(Signal(WARNING, "코스피가 HP 추세 위로 크게 이탈 → 주식 비중 축소 고려",
                              f"추세 대비 {v:+.1%} (±1σ {std:.1%} 초과, {hp.index[-1]:%Y.%m})"))
        elif v < -std:
            out.append(Signal(GOOD, "코스피가 HP 추세 아래로 크게 이탈 → 반등 여지",
                              f"추세 대비 {v:+.1%} (±1σ {std:.1%} 초과, {hp.index[-1]:%Y.%m})"))

    cm = d.get("cap_m2")
    if cm is not None and len(cm) > 12:
        avg, v = analysis.long_average(cm, KIM_AVG_SINCE), cm.iloc[-1]
        if v <= KIM_CAP_M2_BUY:
            out.append(Signal(GOOD, "시가총액/M2 비율 60% 이하 → 본격 매수 구간",
                              f"{v:.1f}% (매수 기준 {KIM_CAP_M2_BUY:.0f}%, 과거 평균 {avg:.1f}%)"))
        elif v > avg:
            out.append(Signal(INFO, "시가총액/M2 비율 과거 평균 위",
                              f"{v:.1f}% (평균 {avg:.1f}%, 매수 기준 {KIM_CAP_M2_BUY:.0f}%)"))

    bf = d.get("buffett")
    if bf is not None and len(bf) > 12:
        avg, std, v = analysis.long_average(bf, KIM_AVG_SINCE), bf.std(), bf.iloc[-1]
        if v > avg + std:
            out.append(Signal(WARNING, "버핏지수(코스피 시가총액 / 명목 GDP) 고평가 구간", f"{v:.0f}% (평균 {avg:.0f}% + 1σ 초과)"))
    return out


def gold_signals(d: dict) -> list[Signal]:
    """금 괴리율 (마지막 종가 기준). 영상식 배지로 수준을 정하고 두 모델이 엇갈리면 함께 적는다."""
    s = d.get("gold_spot")
    if s is None:
        return []
    bv, bo = gold.badge(s.gap_video), gold.badge(s.gap_ols)
    level = {"고평가": WARNING, "다소 고평가": INFO, "중립": None, "저평가": GOOD}[bv]
    detail = f"영상식 {s.gap_video:+.1f}% · 2000~2023 고정 OLS {s.gap_ols:+.1f}% ({bo}), {s.asof:%m/%d} 종가 기준"
    if level is None:
        return [Signal(INFO, "금 모델 간 판단 엇갈림", detail, GOLD)] if bv != bo else []
    return [Signal(level, f"금 {bv} 구간" + (" (모델 간 엇갈림)" if bv != bo else ""), detail, GOLD)]
