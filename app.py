"""경제 상황판 — 실행: streamlit run app.py"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from board import analysis, cache, charts, ecos, export, exports, fred, gold, kosis, oecd, signals, yahoo
from board.config import (EXPORT_SECTORS, HP_LAMBDA, KIM_AVG_SINCE, KIM_CAP_M2_BUY, LEAD_CORR_SINCE, NSI_LEAD_MONTHS,
                          SERIES, SPREAD_LEAD_MONTHS, US_HY_ALERT)

load_dotenv(Path(__file__).resolve().parent / ".env")
st.set_page_config(page_title="경제 상황판", page_icon="📈", layout="wide")

LEVEL_STYLE = {
    signals.CRITICAL: ("🔴", st.error),
    signals.WARNING: ("🟠", st.warning),
    signals.INFO: ("🔵", st.info),
    signals.GOOD: ("🟢", st.success),
}


# ---------------- 데이터 ----------------
@st.cache_data(ttl=300, show_spinner="데이터를 불러오는 중…")
def load_all(max_age_hours: float, token: int, force: bool) -> tuple[dict, dict]:
    """token 은 '다시 받기'를 누를 때마다 바뀌어 캐시를 우회한다."""
    raw, errors = {}, {}
    for key, s in SERIES.items():
        raw[key], err = ecos.load(s, max_age_hours, force)
        if err:
            errors[key] = err
    for key in kosis.SERIES:  # ECOS에 아직 없는 최근 달 보충
        recent, err = kosis.load(key, max_age_hours, force)
        raw[key] = kosis.update_recent(raw[key], recent)
        if err:
            errors[f"kosis_{key}"] = err
    for key in fred.SERIES:
        raw[key], err = fred.load(key, max_age_hours, force)
        if err:
            errors[key] = err
    for key in yahoo.SERIES:
        raw[key], err = yahoo.load(key, max_age_hours, force)
        if err:
            errors[key] = err
    for key in yahoo.DAILY:
        raw[key], err = yahoo.load_daily(key, max_age_hours, force)
        if err:
            errors[key] = err
    for key in oecd.SERIES:
        raw[key], err = oecd.load(key, max_age_hours, force)
        if err:
            errors[key] = err
    return raw, errors


def build(raw: dict) -> dict:
    """원자료 → 화면에서 쓰는 가공 시계열."""
    raw = {k: v for k, v in raw.items() if v is not None and not v.empty}  # 빈 시계열은 '없음'으로
    d = dict(raw)
    if "ktb_10y" in raw and "ktb_1y" in raw:
        sp = analysis.spread(raw["ktb_10y"], raw["ktb_1y"])
        if not sp.daily.empty:
            d["kr_spread"] = sp
            d["kr_spread_m"] = sp.monthly
    if "corp_aa_3y" in raw and "ktb_3y" in raw:
        cs = analysis.spread(raw["corp_aa_3y"], raw["ktb_3y"]).daily
        if not cs.empty:
            d["credit_spread"] = cs
    if "nsi" in raw:
        ma = analysis.nsi_ma3(raw["nsi"])
        if not ma.empty:
            d["nsi_ma3"] = ma
            if "cli_cycle" in raw:
                d["nsi_cli_diverge"] = analysis.divergence(ma, raw["cli_cycle"])
    if "mfg_inv_sa" in raw and "mfg_ship_sa" in raw:
        ratio = analysis.inventory_ratio(raw["mfg_inv_sa"], raw["mfg_ship_sa"])
        if not ratio.empty:
            d["inv_ratio"] = ratio
    if "mfg_prod" in raw:
        ma3 = analysis.yoy_ma3(raw["mfg_prod"])
        if not ma3.empty:
            d["mfg_prod_ma3"] = ma3
    ex = exports.build_exports(raw.get("export_total"))
    d["exports"] = ex
    d["sector_exports"] = exports.build_sector_exports({name: raw.get(k) for k, name in EXPORT_SECTORS.items()})
    if "kospi_close" in raw:
        # ECOS 월말 종가는 한 달 늦게 나오므로 그 뒤 달은 Yahoo 종가로 이어 붙인다
        d["kospi_ext"] = analysis.extend_with(raw["kospi_close"], raw.get("kospi_yahoo"))
    if "kospi_close" in raw and not ex.empty:
        try:  # 적정 코스피 계수는 지금 받은 데이터 전체로 추정한다
            fit = analysis.fit_loglog(raw["kospi_close"], ex["daily_avg"])
        except ValueError:
            fit = None
        if fit is not None:
            fair = analysis.fair_kospi(ex["daily_avg"], fit.scale, fit.b)
            g = analysis.gap(d["kospi_ext"], fair)  # 계수는 ECOS 확정치로, 괴리율은 최근 달까지
            if not g.empty:
                d["kospi_fit"], d["kospi_fair"], d["kospi_gap"] = fit, fair, g
    build_kim(raw, d, ex)
    build_gold(raw, d)
    return d


def build_gold(raw: dict, d: dict) -> None:
    """금 월평균 프레임(두 모델 적정가·괴리율)과 마지막 종가 기준 요약."""
    if not all(k in raw for k in ("gold", "dxy", "us10y", "us_cpi")):
        return
    m = gold.monthly_frame(raw["gold"], raw["dxy"], raw["us10y"], raw["us_cpi"], raw.get("sp500_daily"))
    try:
        ols = gold.fit_ols(m)
    except ValueError:
        return
    d["gold_m"], d["gold_ols"] = gold.add_fair(m, ols), ols
    d["gold_spot"] = gold.spot(d["gold_m"], raw["gold"], raw["dxy"], raw["us10y"], raw["us_cpi"], ols)


def build_kim(raw: dict, d: dict, ex: pd.DataFrame) -> None:
    """HP 추세 이탈, 수출 증가율 3개월 평균, 시가총액/M2, 버핏지수."""
    if "kospi_ext" in d:
        kospi = d["kospi_ext"]
        if len(kospi) > 24:
            d["kospi_hp"] = analysis.trend_gap(kospi, HP_LAMBDA)
    if not ex.empty:
        ma3 = analysis.yoy_ma3(ex["total"])
        if not ma3.empty:
            d["export_yoy_ma3"] = ma3
    kospi = d.get("kospi_ext", pd.Series(dtype=float))
    for key, other, fn in [("cap_m2", "m2_old", analysis.cap_to_m2), ("buffett", "gdp_nominal", analysis.buffett)]:
        if "kospi_cap" in raw and other in raw:
            ratio = fn(raw["kospi_cap"], raw[other])
            if not ratio.empty:
                d[key], d[f"{key}_est"] = analysis.estimate_latest(ratio, kospi)


# 화면에 그린 그래프를 탭 경로와 함께 모아 두었다가 "전체 그래프 캡처"에서 내보낸다
PATH: list[str] = []
CHARTS: list[export.Chart] = []


def show(fig) -> None:
    st.plotly_chart(fig, width="stretch")
    CHARTS.append(export.Chart(tuple(PATH), fig))


def missing(*names: str) -> None:
    st.info("데이터가 없습니다: " + ", ".join(names) + ". 왼쪽 사이드바의 데이터 상태를 확인하세요.")


# ---------------- 사이드바 ----------------
with st.sidebar:
    st.header("설정")
    refresh_min = st.select_slider("화면 자동 새로고침", options=[0, 5, 10, 30, 60], value=10,
                                   format_func=lambda m: "끄기" if m == 0 else f"{m}분마다")
    max_age = st.select_slider("발표 확인 주기", options=[1, 3, 6, 12, 24], value=3,
                               format_func=lambda h: f"{h}시간", help="캐시가 이 시간보다 오래되면 원본에서 다시 받습니다")
    st.session_state.setdefault("token", 0)
    force_now = st.button("지금 원본에서 다시 받기", width="stretch")
    if force_now:
        st.session_state.token += 1
    if not ecos.api_key():
        st.warning("ECOS_API_KEY가 없습니다. `.env` 파일에 한국은행 ECOS 인증키를 넣어 주세요. (README 참고)")

raw, errors = load_all(max_age, st.session_state.token, force_now)
d = build(raw)


def reload():
    """자동 새로고침 때 최신 데이터를 다시 읽는다 (캐시가 오래됐으면 원본에서 받음)."""
    global raw, d
    raw, _ = load_all(max_age, st.session_state.token, False)
    d = build(raw)


with st.sidebar:
    st.subheader("그래프 내보내기")
    st.caption("지금 화면에 그려진 모든 그래프(선택한 기간·시차 그대로)를 이미지로 저장합니다.")
    if st.button("전체 그래프 캡처", width="stretch", icon="📷"):
        charts_now = export.number_duplicates(st.session_state.get("charts", []))
        if not charts_now:
            st.warning("아직 그려진 그래프가 없습니다. 화면이 다 뜬 뒤 다시 눌러 주세요.")
        else:
            try:
                with st.spinner(f"그래프 {len(charts_now)}개를 이미지로 만드는 중… (30초~1분)"):
                    pngs = export.render_png(charts_now)
                stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
                st.session_state["export"] = {
                    "stamp": stamp, "n": len(pngs),
                    "pdf": export.to_pdf(pngs), "zip": export.to_zip(charts_now, pngs),
                }
            except Exception as e:
                st.error(f"캡처에 실패했습니다: {e}. Chrome이나 Edge가 설치되어 있어야 합니다.")
    ex_files = st.session_state.get("export")
    if ex_files:
        st.caption(f"{ex_files['stamp'].replace('_', ' ')} 캡처, 그래프 {ex_files['n']}개")
        c1, c2 = st.columns(2)
        c1.download_button("PDF", ex_files["pdf"], f"경제상황판_{ex_files['stamp']}.pdf", "application/pdf",
                           width="stretch", on_click="ignore", icon="📄")
        c2.download_button("PNG (ZIP)", ex_files["zip"], f"경제상황판_{ex_files['stamp']}.zip", "application/zip",
                           width="stretch", on_click="ignore", icon="🗂️")

    st.subheader("데이터 상태")
    rows = []
    names = {**{k: s.name for k, s in SERIES.items()}, **{k: v[1] for k, v in fred.SERIES.items()},
             **{k: v[1] for k, v in yahoo.SERIES.items()}, **{k: v[1] for k, v in yahoo.DAILY.items()},
             **{k: v[1] for k, v in oecd.SERIES.items()}}
    for key, name in names.items():
        s = raw.get(key)
        age = cache.age_hours(key)
        rows.append({"지표": name, "최근 시점": "-" if s is None or s.empty else f"{s.index[-1]:%Y-%m-%d}",
                     "캐시": "-" if age is None else f"{age:.1f}시간 전"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    for e in errors.values():
        st.caption(f"⚠️ {e}")


# ---------------- 본문 ----------------
def metric(col, label, s, fmt, unit="", delta_fmt=None, when="%Y.%m"):
    if s is None or len(s) == 0:
        col.metric(label, "-")
        return
    delta = None
    if delta_fmt and len(s) > 1:
        delta = delta_fmt.format(s.iloc[-1] - s.iloc[-2])
    col.metric(label, fmt.format(s.iloc[-1]) + unit, delta, help=f"기준: {s.index[-1]:{when}}")


def show_signals(sigs: list) -> None:
    if not sigs:
        return st.success("현재 경보 없음", icon="🟢")
    for s in sigs:
        icon, box = LEVEL_STYLE[s.level]
        box(f"**{s.title}** — {s.detail}", icon=icon)


def header() -> list:
    st.title("경제 상황판")
    sigs = signals.evaluate(d)
    counts = []
    for region in (signals.KR, signals.US, signals.GOLD):
        mine = [s for s in sigs if s.region == region]
        worst = mine[0].level if mine else signals.GOOD  # evaluate 는 심각한 순으로 정렬해 돌려준다
        counts.append(f"{LEVEL_STYLE[worst][0]} {region} 경보 {len(mine)}건")
    st.caption(f"마지막 갱신 {datetime.now():%Y-%m-%d %H:%M:%S}  ·  " + "  ·  ".join(counts))
    return sigs


def summary_kr(sigs: list) -> None:
    cols = st.columns(6)
    metric(cols[0], "선행지수 순환변동치", d.get("cli_cycle"), "{:.1f}", delta_fmt="{:+.1f}")
    metric(cols[1], "OECD 한국 선행지수", d.get("oecd_cli_kor"), "{:.2f}", delta_fmt="{:+.2f}")
    metric(cols[2], "금리차 10Y−1Y", d.get("kr_spread").daily if d.get("kr_spread") else None, "{:+.2f}", "%p",
           "{:+.2f}", when="%Y-%m-%d")
    metric(cols[3], "신용스프레드", d.get("credit_spread"), "{:.2f}", "%p", "{:+.3f}", when="%Y-%m-%d")
    metric(cols[4], "뉴스심리 3개월 평균", d.get("nsi_ma3"), "{:.1f}", delta_fmt="{:+.1f}")
    gap = d.get("kospi_gap")
    metric(cols[5], "코스피 괴리율", None if gap is None else gap * 100, "{:+.1f}", "%", "{:+.1f}")
    show_signals([s for s in sigs if s.region == signals.KR])


def summary_us(sigs: list) -> None:
    cols = st.columns(4)
    metric(cols[0], "금리차 10Y−3M", d.get("us_t10y3m"), "{:+.2f}", "%p", "{:+.2f}", when="%Y-%m-%d")
    metric(cols[1], "하이일드 스프레드", d.get("us_hy_oas"), "{:.2f}", "%", "{:+.2f}", when="%Y-%m-%d")
    metric(cols[2], "국채 10년 (월평균)", d.get("us_gs10"), "{:.2f}", "%", "{:+.2f}")
    metric(cols[3], "S&P500", d.get("sp500"), "{:,.0f}", delta_fmt="{:+,.0f}")
    show_signals([s for s in sigs if s.region == signals.US])


def summary_gold(sigs: list) -> None:
    s = d.get("gold_spot")
    if s is None:
        return missing("금 선물", "달러 인덱스", "미국 국채 10년", "미국 CPI")
    cols = st.columns(4)
    cols[0].metric("금 종가 (달러/온스)", f"${s.gold:,.0f}", f"전월 평균 대비 {(s.gold / s.prev['gold'] - 1) * 100:+.1f}%",
                   help=f"{s.asof:%Y-%m-%d} 종가 (GC=F 선물)")
    lo, hi = sorted([s.fair_video, s.fair_ols])
    cols[1].metric("적정가: 두 모델의 범위" + (" (CPI 잠정)" if s.cpi_carried else ""), f"${lo:,.0f} ~ ${hi:,.0f}",
                   help=f"영상식 ${s.fair_video:,.0f} · 2000~2023 고정 OLS ${s.fair_ols:,.0f}"
                        + (f". 이번 달 CPI가 아직 발표되지 않아 {s.cpi_asof:%Y-%m} 값을 썼습니다" if s.cpi_carried else ""))
    cols[2].metric("괴리율: 영상식", f"{s.gap_video:+.1f}%", gold.badge(s.gap_video), delta_color="off")
    cols[3].metric("괴리율: 2000~2023 고정 OLS", f"{s.gap_ols:+.1f}%", gold.badge(s.gap_ols), delta_color="off")
    show_signals([x for x in sigs if x.region == signals.GOLD])


def tab_gold_fair():
    m, s, ols = d.get("gold_m"), d.get("gold_spot"), d.get("gold_ols")
    if m is None:
        return missing("금 선물", "달러 인덱스", "미국 국채 10년", "미국 CPI")
    st.markdown("**ln 금 = a + b·ln CPI + c·ln 달러 인덱스 + d·10년물 금리(%)**  ·  괴리율 = 금 / 적정가 − 1")
    st.caption("영상식 = 김영익 교수가 2000년 1월~2026년 12월 24일 데이터로 회귀 분석해 소개한 계수 "
               "(미국 CPI 1% 상승 → 금 +3.73%, 달러 인덱스 1% 하락 → 금 +1.38%). "
               "출처: [「금과 S&P500의 흐름이 달라지고 있습니다」, 김영익의 경제스쿨, 2026-12-29](https://www.youtube.com/watch?v=yckNMy52ybo)")
    coef = pd.DataFrame({"영상식": gold.VIDEO, "2000~2023 고정 OLS": ols}).T
    coef.columns = ["a (상수)", "b (ln CPI)", "c (ln 달러)", "d (10년물)"]
    left, right = st.columns([3, 2])
    with left:
        st.dataframe(coef.style.format("{:+.3f}"), width="stretch")
    with right:
        st.markdown("**적정가 민감도 (영상식 기준)**")
        for k, v in gold.sensitivity(gold.VIDEO).items():
            st.markdown(f"- {k} → 적정가 **{v:+.1f}%**")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2010, key="gold_since"))
    show(charts.gold_fair_chart(m, since))
    st.caption(f"차트와 표는 월평균이고, {m.index[-1]:%Y.%m}은 {s.asof:%m월 %d일}까지의 평균입니다. 위의 요약 카드는 마지막 종가로 계산합니다. "
               "두 모델의 범위는 통계적 신뢰구간이 아니라 두 추정치의 차이이며, 실제 적정가는 범위 밖에 있을 수 있습니다. "
               "영상식은 2026년 12월까지의 데이터로 추정돼 전 구간에 사후 편향이 있고, 고정 OLS는 2024년 이후만 사후 편향이 없습니다. "
               "2000~2026 월별 자료 점검에서 공적분 검정을 통과하지 못했으므로(p=0.55) 참고 지표로만 보세요.")
    st.markdown(f"**입력 변수** (마지막 종가 {s.asof:%Y-%m-%d}, 전월 평균 대비)")
    c1, c2, c3 = st.columns(3)
    cpi_mom = d["us_cpi"].pct_change().iloc[-1] * 100
    c1.metric("미국 CPI", f"{s.cpi:,.2f}", f"{cpi_mom:+.2f}% (전월 대비)", delta_color="off",
              help=f"FRED CPIAUCSL 계절조정, {s.cpi_asof:%Y-%m} 발표분")
    c2.metric("달러 인덱스", f"{s.dxy:.2f}", f"{(s.dxy / s.prev['dxy'] - 1) * 100:+.2f}%", delta_color="off")
    c3.metric("미 10년물 금리", f"{s.us10y:.2f}%", f"{(s.us10y - s.prev['us10y']) * 100:+.1f}bp", delta_color="off")
    table = m[["gold", "fair_video", "fair_ols", "gap_video", "gap_ols", "cpi", "dxy", "us10y"]].iloc[::-1].copy()
    table.insert(5, "배지 (영상식)", table["gap_video"].map(gold.badge))
    table.index = [f"{t:%Y-%m}" + (" (CPI 추정)" if p else "") for t, p in zip(table.index, m["cpi_provisional"].iloc[::-1])]
    table.columns = ["금", "영상식", "고정 OLS", "괴리율 (영상식)", "괴리율 (고정 OLS)", "배지 (영상식)", "CPI", "달러", "10년물"]
    st.dataframe(table.style.format({"금": "${:,.0f}", "영상식": "${:,.0f}", "고정 OLS": "${:,.0f}",
                                     "괴리율 (영상식)": "{:+.1f}%", "괴리율 (고정 OLS)": "{:+.1f}%", "CPI": "{:.2f}",
                                     "달러": "{:.2f}", "10년물": "{:.2f}%"}), width="stretch")
    st.caption("배지 기준: −10% 이하 저평가, +10% 이하 중립, +20% 이하 다소 고평가, +20% 초과 고평가. "
               "금은 선물(GC=F), 달러 인덱스(DX-Y.NYB)와 10년물(^TNX)은 Yahoo Finance 일간 종가입니다.")


def tab_gold_sp_dxy():
    m = d.get("gold_m")
    if m is None:
        return missing("금 선물", "달러 인덱스")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2000, key="gold_sp_since"))
    show(charts.gold_sp_dxy_chart(m, since))
    st.caption("월평균 기준입니다. 금/S&P500 상대지수와 달러 인덱스는 수준으로는 상관이 약 −0.68이지만, "
               "월간 변화율로는 약 −0.16이라 단기 타이밍 신호로는 약합니다 (2000.1~2026.11 점검).")


def tab_cli():
    cli = d.get("cli_cycle")
    if cli is None:
        return missing("선행지수 순환변동치")
    n = analysis.streak(cli)
    c1, c2, c3 = st.columns(3)
    c1.metric("최근값", f"{cli.iloc[-1]:.1f}", f"{cli.iloc[-1] - cli.iloc[-2]:+.1f}", help=f"{cli.index[-1]:%Y.%m}")
    c2.metric("연속", f"{abs(n)}개월 {'상승' if n > 0 else '하락' if n < 0 else '보합'}")
    c3.metric("100 대비", "위" if cli.iloc[-1] >= 100 else "아래")
    since = st.slider("시작 연도", 2000, datetime.now().year, 2015, key="cli_since")
    show(charts.cli_chart(cli[cli.index >= str(since)]))
    st.caption(f"최근 자료 {cli.index[-1]:%Y.%m}. 한국은행 ECOS 자료에, ECOS에 아직 올라오지 않은 최근 발표분은 "
               "국가데이터처 KOSIS 경제상황판 값으로 보충합니다.")


def forecast_note(s: pd.Series, name: str, inverse: bool = False, lead: int | None = None) -> None:
    """선행지수 예상용 지표라는 표시와, 데이터로 계산한 선행지수와의 관계. lead 를 주면 그 시차를 기준으로 적는다."""
    msg = "**선행지수 순환변동치의 선행지표** — 앞으로의 선행지수를 예상하기 위한 지표입니다."
    cli = d.get("cli_cycle")
    if cli is not None and lead is not None:
        c = analysis.lead_correlation(s, cli, [lead], LEAD_CORR_SINCE)["corr"].iloc[0]
        msg += f" {name}는 선행지수 순환변동치보다 약 **{lead}개월** 앞섭니다 ({LEAD_CORR_SINCE[:4]}년 이후 상관계수 {c:.2f})."
    elif cli is not None:
        corr = analysis.lead_correlation(s, cli, range(0, 13), LEAD_CORR_SINCE)
        best = corr.loc[corr["corr"].idxmin() if inverse else corr["corr"].idxmax()]
        lag = int(best["lag"])
        when = f"{lag}개월 앞설 때" if lag else "같은 달끼리 비교할 때"
        msg += (f" {LEAD_CORR_SINCE[:4]}년 이후 {name}는 선행지수 순환변동치와 {'반대로' if inverse else '같은 방향으로'} 움직이는 편이며, "
                f"{when} 관계가 가장 강합니다 (상관계수 {best['corr']:.2f}).")
    st.info(msg, icon="🔭")


def tab_esi():
    esi, cli = d.get("esi"), d.get("cli_cycle")
    if esi is None or cli is None:
        return missing("경제심리지수", "선행지수 순환변동치")
    forecast_note(esi, "경제심리지수")
    n = analysis.streak(esi)
    c1, c2, c3 = st.columns(3)
    metric(c1, "경제심리지수", esi, "{:.1f}", delta_fmt="{:+.1f}")
    c2.metric("연속", f"{abs(n)}개월 {'상승' if n > 0 else '하락' if n < 0 else '보합'}")
    metric(c3, "선행지수 순환변동치", cli, "{:.1f}", delta_fmt="{:+.1f}")
    since = str(st.slider("시작 연도", 2003, datetime.now().year, 2015, key="esi_since"))
    show(charts.esi_vs_cli(esi, cli, since))
    st.caption(f"최근 자료는 경제심리지수 {esi.index[-1]:%Y.%m}, 선행지수 {cli.index[-1]:%Y.%m}입니다. "
               "경제심리지수가 먼저 발표되므로 아직 나오지 않은 선행지수의 방향을 가늠하는 데 씁니다. "
               "경제심리지수는 기업과 소비자의 심리를 합친 지수로, 100보다 높으면 과거 평균보다 낙관적입니다 (원계열). "
               "두 지표는 움직이는 폭이 달라 표준화(z-score)해 한 축에 그렸고, 마우스를 올리면 원래 값이 보입니다. "
               "자료: 한국은행, 국가데이터처 (ECOS).")


def tab_inventory():
    ratio, prod = d.get("inv_ratio"), d.get("mfg_prod_ma3")
    if ratio is None:
        return missing("제조업 재고지수", "제조업 출하지수")
    forecast_note(ratio, "재고율지수", inverse=True)
    c1, c2, c3 = st.columns(3)
    # 재고율 상승은 경기에 부정적이라 오르면 빨간색으로 표시한다
    c1.metric("재고율지수", f"{ratio.iloc[-1]:.1f}", f"{ratio.iloc[-1] - ratio.iloc[-2]:+.1f} (전월 대비)",
              delta_color="inverse", help=f"{ratio.index[-1]:%Y.%m}")
    year_ago = ratio.get(ratio.index[-1] - pd.DateOffset(years=1))
    c2.metric("1년 전보다", "-" if year_ago is None else f"{ratio.iloc[-1] - year_ago:+.1f}")
    metric(c3, "제조업 생산 증가율 (3개월 평균)", prod, "{:+.1f}", "%", "{:+.1f}")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2000, key="inv_since"))
    show(charts.inventory_chart(ratio, prod, since))
    st.caption("재고율지수 = 제조업 재고지수 ÷ 출하지수 × 100 (계절조정, 2020=100). 오르면 출하에 비해 재고가 쌓인다는 뜻으로, "
               "생산이 함께 둔화하면 경기 둔화 신호로 봅니다. 월별 변동이 크므로 한 달 값보다 몇 달의 흐름을 보세요. "
               "생산은 원지수 전년동월비의 3개월 이동평균입니다. 자료: 국가데이터처 산업활동동향 (한국은행 ECOS).")


def tab_exports():
    ex = d["exports"]
    if ex.empty:
        return missing("수출금액 합계")
    st.caption(f"한국은행 ECOS 성질별 수출입(관세청 통관 기준), 최근 {ex.index[-1]:%Y년 %m월}. "
               "일평균 수출 = 월 수출액 ÷ 조업일수(평일 1, 토요일 0.5, 일·공휴일 0).")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2015, key="ex_since"))
    show(charts.exports_chart(ex, since))
    table = ex[["total", "workdays", "daily_avg"]].copy()
    table.index = table.index.strftime("%Y-%m")
    table.columns = ["월 수출액(억$)", "조업일수", "일평균(억$)"]
    st.dataframe(table.iloc[::-1].style.format("{:,.1f}"), width="stretch")

    st.subheader("섹터별 수출")
    sec = d["sector_exports"]
    if sec.empty:
        return missing("섹터별 수출")
    months = sorted(sec["month"].unique(), reverse=True)
    m = st.selectbox("월", months, format_func=lambda t: pd.Timestamp(t).strftime("%Y-%m"))
    show(charts.sector_chart(sec, m))
    st.caption("ECOS 성질별 분류 4개 섹터입니다. 막대 옆 숫자는 전년동월비, 비중은 4개 섹터 합계 대비입니다.")


def tab_spread():
    sp, cli, gdp = d.get("kr_spread"), d.get("cli_cycle"), d.get("gdp_yoy")
    if sp is None:
        return missing("국고채 1년·10년")
    forecast_note(sp.monthly, "장단기 금리차", lead=SPREAD_LEAD_MONTHS)
    st.caption(f"금리차 = 국고채 10년 − 1년. 진행 중인 달은 {sp.last_date:%Y년 %m월 %d일}까지의 평균입니다.")
    since = str(st.slider("시작 연도", 2001, datetime.now().year, 2015, key="sp_since"))
    if cli is not None:
        lead = st.slider("금리차를 몇 개월 앞당겨 겹쳐 볼까요", 0, 12, SPREAD_LEAD_MONTHS)
        show(charts.spread_vs_cli(sp.monthly, cli, since, lead))
        corr = analysis.lead_correlation(sp.monthly, cli, range(0, 13), LEAD_CORR_SINCE)
        best = corr.loc[corr["corr"].idxmax()]
        st.markdown(f"**선행 시차별 상관계수** ({LEAD_CORR_SINCE[:4]}년 이후) — 가장 높은 시차: "
                    f"**{int(best['lag'])}개월** (상관계수 {best['corr']:.2f}). 기준으로 쓰는 시차: {SPREAD_LEAD_MONTHS}개월")
        show(charts.lead_corr_chart(corr, "개월", {SPREAD_LEAD_MONTHS}))
    if gdp is not None:
        st.subheader("장단기 금리차로 경제성장률 예상")
        spq = analysis.to_quarter(sp.daily)
        show(charts.spread_vs_gdp(spq, gdp, "2008"))
        corr_q = analysis.lead_correlation(spq, gdp, range(0, 7), LEAD_CORR_SINCE)
        row = corr_q.loc[corr_q["corr"].idxmax()]
        st.caption(f"상관이 가장 높은 시차: 금리차가 **{int(row['lag'])}분기** 앞설 때 상관계수 {row['corr']:.2f} "
                   f"({LEAD_CORR_SINCE[:4]}년 이후, 분기 {int(row['n'])}개)")


def tab_nsi():
    nsi, cli = d.get("nsi_ma3"), d.get("cli_cycle")
    if nsi is None or cli is None:
        return missing("뉴스심리지수", "선행지수 순환변동치")
    forecast_note(nsi, "뉴스심리지수(3개월 이동평균)", lead=NSI_LEAD_MONTHS)
    corr = analysis.lead_correlation(nsi, cli, range(0, 7), LEAD_CORR_SINCE)
    best = int(corr.loc[corr["corr"].idxmax(), "lag"])
    c1, c2 = st.columns([1, 2])
    lead = c1.slider("뉴스심리지수를 앞당길 개월 수", 0, 6, NSI_LEAD_MONTHS)
    since = str(c2.slider("시작 연도", 2005, datetime.now().year, 2008, key="nsi_since"))
    show(charts.nsi_vs_cli(nsi, cli, lead, since, d["nsi_cli_diverge"]))
    st.caption("두 지표는 움직이는 폭이 달라서 표준화(z-score)해 한 축에 그렸습니다. 회색 띠는 전월 대비 방향이 엇갈린 달입니다. "
               "마우스를 올리면 원래 값이 보입니다.")
    st.markdown(f"**선행 시차별 상관계수** — 가장 높은 시차: **{best}개월** (상관계수 {corr['corr'].max():.2f}). "
                f"기준으로 쓰는 시차: {NSI_LEAD_MONTHS}개월")
    show(charts.lead_corr_chart(corr, "개월", {NSI_LEAD_MONTHS}))


def tab_kospi():
    kospi, ex = d.get("kospi_ext"), d["exports"]
    if kospi is None or ex.empty:
        return missing(*(["코스피 월말 종가"] if kospi is None else []), *(["일평균 수출"] if ex.empty else []))

    fit, fair, gap = d.get("kospi_fit"), d.get("kospi_fair"), d.get("kospi_gap")
    if fit is None or gap is None:
        return st.info("코스피와 수출 데이터가 겹치는 달이 부족해 모델을 추정할 수 없습니다.")
    scale, b, std = fit.scale, fit.b, fit.resid_std
    k0m, k1m = gap.index[0], gap.index[-1]
    st.markdown(f"적정 코스피 **K̂ = {scale:.2f} × E^{b:.3f}**  ·  괴리율 G = K / K̂ − 1  ·  표준편차 {std:.1%}")
    st.caption(f"ln K = a + b ln E 를 지금 받은 데이터 전체({k0m:%Y.%m}~{min(k1m, d["kospi_close"].index[-1]):%Y.%m}, {fit.n}개월)로 추정했습니다. "
               f"R² = {fit.r2:.3f}. 새 달이 발표되면 계수도 다시 계산됩니다."
               + (f" ECOS 월말 종가가 아직 없는 {d['kospi_close'].index[-1] + pd.DateOffset(months=1):%Y.%m}부터는 "
                  "Yahoo(^KS11) 종가를 씁니다." if kospi.index[-1] > d["kospi_close"].index[-1] else ""))
    months = list(gap.index)
    default_start = max(0, len(months) - 11)
    start, end = st.select_slider("기간", options=months, value=(months[default_start], months[-1]),
                                  format_func=lambda t: t.strftime("%Y.%m"))
    g = gap[(gap.index >= start) & (gap.index <= end)]

    left, right = st.columns([3, 1])
    with left:
        show(charts.kospi_fair_chart(kospi, fair, g, ex["daily_avg"]))
    with right:
        k0, k1 = kospi.get(start), kospi.get(end)
        f0, f1 = fair.get(start), fair.get(end)
        st.metric(f"코스피 {start:%y.%m} → {end:%y.%m}", f"{k1 / k0 - 1:+.0%}", f"{k0:,.0f} → {k1:,.0f}", delta_color="off")
        st.metric("적정 코스피", f"{f1 / f0 - 1:+.0%}", f"{f0:,.0f} → {f1:,.0f}", delta_color="off")
        st.metric("괴리율", f"{g.iloc[0]:+.0%} → {g.iloc[-1]:+.0%}",
                  "고평가" if g.iloc[-1] > std else "저평가" if g.iloc[-1] < -std else "정상 범위", delta_color="off")
        st.divider()
        st.markdown("**다음 달 시뮬레이션**")
        e_next = st.number_input("일평균 수출 가정 (억 달러)", min_value=1.0, value=float(ex["daily_avg"].dropna().iloc[-1]), step=0.5)
        st.metric("적정 코스피", f"{scale * e_next ** b:,.0f}")

    table = pd.DataFrame({"코스피": kospi, "적정": fair, "괴리율": gap, "일평균 수출": ex["daily_avg"]}).loc[g.index]
    table.index = table.index.strftime("%Y-%m")
    st.dataframe(table.iloc[::-1].style.format({"코스피": "{:,.2f}", "적정": "{:,.0f}", "괴리율": "{:+.1%}", "일평균 수출": "{:.1f}"}),
                 width="stretch")


def tab_us_spread():
    us = d.get("us_t10y3m")
    if us is None:
        return missing("미국 10년 − 3개월")
    since = str(st.slider("시작 연도", 1990, datetime.now().year, 2015, key="us_since"))
    kr = d.get("kr_spread_m")
    show(charts.us_spread_chart(us, kr, since))
    st.caption("붉은 띠는 미국 금리차가 0%p 아래로 역전된 구간입니다.")


def tab_credit_kr():
    st.subheader("회사채 3년 AA− − 국고채 3년")
    cs = d.get("credit_spread")
    if cs is None:
        return missing("회사채 3년 AA−, 국고채 3년")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2015, key="cs_since"))
    show(charts.credit_spread_chart(cs, since))
    st.caption("회색 띠는 2000년 이후 장기 평균 ±1 표준편차입니다.")


def tab_credit_us():
    st.subheader("하이일드 신용스프레드 (ICE BofA OAS)")
    hy = d.get("us_hy_oas")
    if hy is None:
        return missing("미국 하이일드 스프레드")
    show(charts.us_hy_chart(hy, US_HY_ALERT))
    st.caption(f"경계 수준은 장기 평균 {US_HY_ALERT}%입니다. FRED는 이 지표를 최근 3년치만 제공합니다.")


def tab_market_rate():
    cli, ktb3 = d.get("cli_cycle"), d.get("ktb_3y")
    if cli is None or ktb3 is None:
        return missing("선행지수 순환변동치", "국고채 3년")
    rate_m = analysis.to_month(ktb3)
    st.markdown("**선행지수 순환변동치가 하락할 때 시장금리도 하락하는지 봅니다.**")
    n = analysis.streak(cli)
    c1, c2, c3 = st.columns(3)
    metric(c1, "선행지수 순환변동치", cli, "{:.1f}", delta_fmt="{:+.1f}")
    c2.metric("선행지수 연속", f"{abs(n)}개월 {'상승' if n > 0 else '하락' if n < 0 else '보합'}")
    metric(c3, "국고채 3년 (월평균)", rate_m, "{:.2f}", "%", "{:+.2f}")
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2011, key="mr_since"))
    show(charts.cli_vs_market_rate(cli, rate_m, since))
    level = analysis.lead_correlation(cli, rate_m, [0], since)["corr"].iloc[0]
    change = analysis.lead_correlation(cli.diff(6).dropna(), rate_m.diff(6).dropna(), [0], since)["corr"].iloc[0]
    st.caption(f"왼쪽 축은 선행지수, 오른쪽 축은 금리입니다. {since}년 이후 같은 달끼리의 상관계수는 수준 {level:.2f}, "
               f"6개월 변화 {change:.2f}입니다. 두 축의 눈금은 따로 정한 것이라 선이 겹치거나 만나는 위치에는 의미가 없습니다. "
               f"{rate_m.index[-1]:%Y.%m} 금리는 {ktb3.index[-1]:%m월 %d일}까지의 평균입니다. "
               "자료: 한국은행 ECOS (원자료: 금융투자협회, 국가데이터처).")


def tab_rates():
    ktb3, base = d.get("ktb_3y"), d.get("base_rate")
    if ktb3 is None or base is None:
        return missing(*(["국고채 3년"] if ktb3 is None else []), *(["기준금리"] if base is None else []))
    market_m, base_m = analysis.to_month(ktb3), analysis.to_month(base)
    if len(market_m) < 24 or len(base_m) < 24:
        return st.info("비교하려면 2년 이상의 월별 데이터가 필요합니다.")
    trend = analysis.exp_trend(market_m[market_m.index >= "2001-01"], extend_months=24)
    since = str(st.slider("시작 연도", 2000, datetime.now().year, 2001, key="rate_since"))
    show(charts.market_vs_base_chart(market_m, base_m, trend, since))
    st.caption("파란 점선은 2001년 이후 국고채 3년 월평균에 맞춘 지수 추세선이고, 끝의 점선은 2년 연장한 것입니다.")

    c1, c2 = st.columns(2)
    with c1:
        corr_all = analysis.lead_correlation(market_m, base_m, range(0, 13), "2000-01")
        corr_15 = analysis.lead_correlation(market_m, base_m, range(0, 13), LEAD_CORR_SINCE)
        b_all = corr_all.loc[corr_all["corr"].idxmax()]
        b_15 = corr_15.loc[corr_15["corr"].idxmax()]
        st.markdown("**국고채 3년이 기준금리에 앞서는 시차**")
        st.markdown(f"- 2000년 이후: **{int(b_all['lag'])}개월** 선행 (상관계수 {b_all['corr']:.2f})\n"
                    f"- 2015년 이후: **{int(b_15['lag'])}개월** 선행 (상관계수 {b_15['corr']:.2f})")
        show(charts.lead_corr_chart(corr_15, "개월", {int(b_15["lag"])}))
        st.caption("막대는 2015년 이후 기준입니다.")
    with c2:
        end = f"{min(base_m.index[-1], market_m.index[-1]):%Y-%m}"
        lv = analysis.level_comparison(market_m, base_m, "2000-01", end)
        st.markdown(f"**평균 수준 비교** (2000.01 ~ {end.replace('-', '.')}, {lv['n']}개월)")
        st.metric("국고채 3년 평균", f"{lv['market']:.2f}%")
        st.metric("기준금리 평균", f"{lv['base']:.2f}%")
        st.metric("차이 / 비율", f"{lv['diff']:+.2f}%p", f"{lv['ratio']:.2f}배", delta_color="off")
        gap_now = market_m.iloc[-1] - base_m.iloc[-1]
        st.metric("현재 차이", f"{gap_now:+.2f}%p", f"평균 대비 {gap_now - lv['diff']:+.2f}%p", delta_color="off",
                  help=f"{market_m.index[-1]:%Y.%m} 월평균 기준")


def rate_vs_stock(prefix: str, rate_m: pd.Series, stock: pd.Series, rate_name: str, stock_name: str,
                  max_lag: int):
    """금리와 주가: 원 시계열, 시차별 상관계수, 금리 역수를 앞으로 이동한 선행 그래프."""
    since = str(st.slider("시작 연도", 2001, datetime.now().year, 2001, key=f"{prefix}_since"))
    show(charts.rate_vs_stock_chart(rate_m, stock, since, stock_name, rate_name))
    st.caption(f"{rate_name} 금리와 {stock_name}를 같은 시점끼리 겹쳤습니다. 단위가 달라 표준화(z-score)해 한 축에 그렸고, "
               "마우스를 올리면 원래 값이 보입니다.")

    corr = analysis.lead_correlation(rate_m, stock, range(0, max_lag + 1), "2000-01")
    same = corr.set_index("lag").loc[0]
    best = corr.loc[corr["corr"].idxmin()]  # 음의 상관이 가장 강한 시차
    cols = st.columns(2)
    cols[0].metric("같은 달 상관계수", f"{same['corr']:.2f}", help=f"2000년 이후 {int(same['n'])}개월")
    cols[1].metric("금리가 앞서는 시차", f"{int(best['lag'])}개월", f"상관계수 {best['corr']:.2f}", delta_color="off")
    st.markdown(f"**{rate_name} 금리를 앞당겼을 때 {stock_name}와의 상관계수** "
                "(2000년 이후, 음수일수록 금리가 오르면 주가가 내리는 관계)")
    show(charts.lead_corr_chart(corr, "개월", {int(best["lag"])}))

    st.subheader("금리 선행성과 주가")
    inv = analysis.inverse_rate(rate_m)
    shift = st.slider("금리 역수를 몇 개월 앞으로 이동할까요", 0, max_lag, int(best["lag"]), key=f"{prefix}_shift",
                      help="기본값은 위에서 계산한, 음의 상관이 가장 강한 시차입니다")
    show(charts.inverse_rate_lead_chart(inv, stock, shift, since, stock_name, rate_name))
    st.caption(f"{rate_name} 금리의 역수×100을 {shift}개월 앞으로 옮겨 {stock_name}와 겹쳤습니다. "
               "금리가 내리면 역수가 올라 주가와 같은 방향이 됩니다. "
               "둘은 단위가 달라 표준화(z-score)해 한 축에 그렸고, 마우스를 올리면 원래 값이 보입니다. "
               f"점선과 회색 구간은 {stock_name} 마지막 달 이후로, 이동한 금리 역수가 미리 보여 주는 부분입니다.")


def tab_rate_stock_kr():
    ktb10, kospi = d.get("ktb_10y"), d.get("kospi_close")
    if ktb10 is None or kospi is None:
        return missing(*(["국고채 10년"] if ktb10 is None else []), *(["코스피 월말 종가"] if kospi is None else []))
    rate_vs_stock("rk", analysis.to_month(ktb10), kospi, "국고채 10년", "코스피", 18)


def tab_rate_stock_us():
    gs10, spx = d.get("us_gs10"), d.get("sp500")
    if gs10 is None or spx is None:
        return missing(*(["미국 국채 10년"] if gs10 is None else []), *(["S&P500"] if spx is None else []))
    rate_vs_stock("ru", gs10, spx, "미국 국채 10년", "S&P500", 72)


def since_slider(key: str, default: int = 2010) -> str:
    return str(st.slider("시작 연도", 2001, datetime.now().year, default, key=key))


def tab_oecd():
    ok, g20, cli = d.get("oecd_cli_kor"), d.get("oecd_cli_g20"), d.get("cli_cycle")
    if ok is None:
        return missing("OECD 한국 선행지수")
    n = analysis.streak(ok)
    peak = ok[ok.index >= ok.index[-1] - pd.DateOffset(months=24)].idxmax()
    c1, c2, c3 = st.columns(3)
    c1.metric("OECD 한국 선행지수", f"{ok.iloc[-1]:.2f}", f"{ok.iloc[-1] - ok.iloc[-2]:+.2f}", help=f"{ok.index[-1]:%Y.%m}")
    c2.metric("연속", f"{abs(n)}개월 {'상승' if n > 0 else '하락' if n < 0 else '보합'}")
    c3.metric("최근 2년 고점", f"{peak:%Y.%m}", f"{ok.loc[peak]:.2f}", delta_color="off")
    since = since_slider("oecd_since")
    show(charts.oecd_direction_chart(ok, g20, cli, d.get("kospi_ext"), since))
    msg = ("코스피는 방향이 중요하고, 방향은 선행지수로 봅니다. 선행지수가 내리는 동안 코스피는 추세적으로 오르기 어렵고, "
           "그 사이의 반등은 일시적일 가능성이 큽니다. OECD 한국 선행지수는 국가데이터처 순환변동치보다 약 20일 먼저 발표됩니다.")
    if cli is not None:
        corr = analysis.lead_correlation(ok, cli, range(0, 7), LEAD_CORR_SINCE)
        best = corr.loc[corr["corr"].idxmax()]
        msg += (f" {LEAD_CORR_SINCE[:4]}년 이후 순환변동치와 상관이 가장 높은 시차는 **{int(best['lag'])}개월** "
                f"(상관계수 {best['corr']:.2f})입니다. 기준 시차는 약 1개월입니다.")
    st.caption(msg)


def tab_export_ma3():
    ma3, ok = d.get("export_yoy_ma3"), d.get("oecd_cli_kor")
    if ma3 is None:
        return missing("수출금액 합계")
    lead_default = 2
    if ok is not None:
        corr = analysis.lead_correlation(ok, ma3, range(0, 7), LEAD_CORR_SINCE)
        lead_default = int(corr.loc[corr["corr"].idxmax(), "lag"])
    c1, c2 = st.columns([1, 2])
    lead = c1.slider("OECD 한국 선행지수를 몇 개월 앞당겨 겹쳐 볼까요", 0, 6, lead_default, key="ex_ma3_lead")
    with c2:
        since = since_slider("ex_ma3_since")
    show(charts.export_ma3_chart(ma3, ok, lead, since))
    recent = ma3[ma3.index >= ma3.index[-1] - pd.DateOffset(months=12)]
    msg = (f"월 수출액 전년동월비의 3개월 이동평균으로 증가율이 정점을 지났는지 봅니다. "
           f"최근 12개월 고점은 **{recent.idxmax():%Y.%m} ({recent.max():+.1f}%)**, "
           f"최근 {ma3.index[-1]:%Y.%m}은 {ma3.iloc[-1]:+.1f}%입니다.")
    if ok is not None:
        msg += f" 상관이 가장 높은 시차: OECD 선행지수가 **{lead_default}개월** 앞섬 (기준 약 2개월)."
    st.caption(msg)


def tab_hp():
    hp = d.get("kospi_hp")
    if hp is None:
        return missing("코스피 월말 종가")
    std, v = hp["gap"].std(), hp["gap"].iloc[-1]
    c1, c2, c3 = st.columns(3)
    c1.metric("현재 추세 이탈률", f"{v:+.1%}", "위로 크게 이탈 (비중 축소)" if v > std else
              "아래로 크게 이탈 (반등 여지)" if v < -std else "정상 범위", delta_color="off", help=f"{hp.index[-1]:%Y.%m}")
    c2.metric("최대 상방 이탈", f"{hp['gap'].max():+.1%}", f"{hp['gap'].idxmax():%Y.%m}", delta_color="off")
    c3.metric("±1 표준편차", f"{std:.1%}")
    since = since_slider("hp_since")
    show(charts.hp_gap_chart(hp, since))
    last_src = "Yahoo ^KS11 종가" if hp.index[-1] > d["kospi_close"].index[-1] else "ECOS 월말 종가"
    st.caption(f"월간 코스피({hp.index[0]:%Y.%m}~)에 HP 필터(λ = {HP_LAMBDA:,})를 적용했습니다. 마지막 달은 {last_src}입니다. "
               "추세에서 위로 크게 벗어나면 주식 비중을 줄이고, 아래로 크게 벗어나면 반등할 수 있다고 봅니다. "
               "HP 추세는 끝부분이 새 데이터에 따라 바뀝니다.")


def tab_cap_m2():
    cm = d.get("cap_m2")
    if cm is None:
        return missing("코스피 시가총액", "구 M2")
    est = d.get("cap_m2_est")
    avg = analysis.long_average(cm, KIM_AVG_SINCE)
    c1, c2, c3 = st.columns(3)
    c1.metric("현재" + (" (추정)" if est is not None else ""), f"{cm.iloc[-1]:.1f}%", help=f"{cm.index[-1]:%Y.%m}")
    c2.metric(f"과거 평균 ({KIM_AVG_SINCE[:4]}~작년)", f"{avg:.1f}%")
    c3.metric("매수 기준", f"{KIM_CAP_M2_BUY:.0f}%", f"{cm.iloc[-1] - KIM_CAP_M2_BUY:+.1f}%p", delta_color="off")
    since = since_slider("cm_since")
    show(charts.ratio_chart(cm, avg, since, "시가총액/M2", est, buy=KIM_CAP_M2_BUY))
    st.caption(f"코스피 시가총액 ÷ 구M2(신M2 + 수익증권). 풀린 돈에 비해 주가가 얼마나 올랐는지 봅니다. "
               f"이 비율이 **{KIM_CAP_M2_BUY:.0f}% 근처나 그 아래**로 내려오면 본격적으로 주식을 사도 되는 시기로 봅니다."
               + (f" 마지막 점({est:%Y.%m})은 M2를 직전 달 그대로 두고 코스피 변화율만 반영한 추정치입니다." if est is not None else ""))


def tab_buffett():
    bf = d.get("buffett")
    if bf is None:
        return missing("코스피 시가총액", "명목 GDP")
    est = d.get("buffett_est")
    avg, std = analysis.long_average(bf, KIM_AVG_SINCE), bf.std()
    c1, c2, c3 = st.columns(3)
    c1.metric("현재" + (" (추정)" if est is not None else ""), f"{bf.iloc[-1]:.0f}%", help=f"{bf.index[-1]:%Y.%m}")
    c2.metric(f"과거 평균 ({KIM_AVG_SINCE[:4]}~작년)", f"{avg:.0f}%")
    c3.metric("평균 + 1σ", f"{avg + std:.0f}%", "고평가" if bf.iloc[-1] > avg + std else "범위 안", delta_color="off")
    since = since_slider("bf_since")
    show(charts.ratio_chart(bf, avg, since, BUFFETT, est, std=std))
    st.caption("코스피 시가총액 ÷ 최근 4개 분기 한국 명목 GDP 합. 회색 띠는 과거 평균 ±1 표준편차입니다."
               + (f" 마지막 점({est:%Y.%m})은 GDP를 그대로 두고 코스피 변화율만 반영한 추정치입니다." if est is not None else ""))


BUFFETT = "버핏지수 (코스피 시가총액 / 명목 GDP)"
FAIR_TABS = {"일평균 수출 기준": tab_kospi, "HP 추세 이탈": tab_hp, "시가총액 / M2": tab_cap_m2, BUFFETT: tab_buffett}


def tab_fair():
    draw_tabs(FAIR_TABS)


# 선행지수 순환변동치를 예상하기 위한 지표들
LEADING_TABS = {"장단기 금리차": tab_spread, "재고율지수": tab_inventory, "경제심리지수": tab_esi,
                "뉴스심리지수": tab_nsi}


def tab_leading():
    draw_tabs(LEADING_TABS)


RATE_TABS = {"시장금리 vs 선행지수": tab_market_rate, "시장금리 vs 기준금리": tab_rates}


def tab_rate_group():
    draw_tabs(RATE_TABS)


TOTAL_TABS = {"적정 코스피": tab_fair, "금리 vs 주가": tab_rate_stock_kr}


def tab_total():
    draw_tabs(TOTAL_TABS)


KR_TABS = {
    "종합": tab_total, "선행지수": tab_cli, "선행지수 선행지표": tab_leading, "OECD 선행지수": tab_oecd, "수출": tab_exports, "수출 증가율 3개월 평균": tab_export_ma3,
    "신용스프레드": tab_credit_kr,
    "시장금리": tab_rate_group,
}
US_TABS = {"장단기 금리차": tab_us_spread, "신용스프레드": tab_credit_us, "금리 vs 주가": tab_rate_stock_us}
GOLD_TABS = {"적정가": tab_gold_fair, "금/S&P500 · 달러": tab_gold_sp_dxy}


def draw_tabs(groups: dict) -> None:
    for (label, fn), tab in zip(groups.items(), st.tabs(list(groups))):
        with tab:
            PATH.append(label)
            try:
                fn()
            except Exception as e:  # 한 탭이 실패해도 나머지 상황판은 계속 보이게
                st.error(f"이 탭을 그리는 중 오류가 났습니다: {e}")
            finally:
                PATH.pop()


def body():
    reload()
    CHARTS.clear()
    sigs = header()
    kr, us, au = st.tabs(["한국", "미국", "금"])
    for tab, region, summary, groups in [(kr, "한국", summary_kr, KR_TABS), (us, "미국", summary_us, US_TABS),
                                         (au, "금", summary_gold, GOLD_TABS)]:
        with tab:
            PATH[:] = [region]
            summary(sigs)
            draw_tabs(groups)
    PATH.clear()
    st.session_state["charts"] = list(CHARTS)  # 사이드바의 "전체 그래프 캡처"가 쓴다


if refresh_min:
    st.fragment(run_every=f"{refresh_min}m")(body)()
else:
    body()
