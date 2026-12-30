from datetime import date

import numpy as np
import pandas as pd
import pytest

from board import analysis, ecos, exports, fred, kosis, signals
from board.config import SERIES


def monthly(values, start="2020-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


# ---------- 적정 코스피 ----------
def test_fair_kospi_and_gap():
    fair = analysis.fair_kospi(monthly([40.0, 50.0]), scale=100.0, b=1.0)
    assert fair.tolist() == pytest.approx([4000.0, 5000.0])
    g = analysis.gap(monthly([4400.0, 4500.0]), fair)
    assert g.tolist() == pytest.approx([0.10, -0.10])


def test_fit_loglog_recovers_parameters():
    rng = np.random.default_rng(0)
    e = monthly(rng.uniform(10, 60, 200))
    k = 94.26 * e ** 1.047 * np.exp(rng.normal(0, 0.01, 200))
    fit = analysis.fit_loglog(k, e)
    assert fit.b == pytest.approx(1.047, abs=0.02)
    assert fit.scale == pytest.approx(94.26, rel=0.05)
    assert fit.r2 > 0.99


# ---------- 시차 상관 ----------
def test_lead_correlation_finds_lag():
    rng = np.random.default_rng(1)
    leader = monthly(np.cumsum(rng.normal(size=120)))
    target = leader.shift(3, freq="MS").iloc[:-3]  # target(t) = leader(t-3)
    table = analysis.lead_correlation(leader, target, range(0, 7))
    assert int(table.loc[table["corr"].idxmax(), "lag"]) == 3
    assert table.set_index("lag").loc[3, "corr"] == pytest.approx(1.0)


def test_streak():
    assert analysis.streak(monthly([100, 101, 102, 103])) == 3
    assert analysis.streak(monthly([103, 101, 102, 101, 100])) == -2
    assert analysis.streak(monthly([100, 100])) == 0


def test_inventory_ratio_uses_common_months():
    r = analysis.inventory_ratio(monthly([110.0, 90.0, 95.0]), monthly([100.0, 120.0]))
    assert r.tolist() == pytest.approx([110.0, 75.0])


def test_kosis_parse_and_missing_chart():
    html = '<div class="ChartArea" id="chartArea_641" data-vlarr="104.1|103.8|103.4" data-wrtpnttmarr="2026.09|2026.10|2026.11">'
    s = kosis.parse(html, "641")
    assert s.tolist() == [104.1, 103.8, 103.4] and s.index[-1] == pd.Timestamp("2026-11-01")
    with pytest.raises(ValueError):
        kosis.parse(html, "592")


def test_kosis_update_recent():
    base = monthly([104.2, 104.1, 103.7], "2026-08")
    out = kosis.update_recent(base, monthly([104.1, 103.8, 103.4], "2026-09"))
    assert out.tolist() == [104.2, 104.1, 103.8, 103.4]  # 새 달을 붙이고 수정된 10월도 반영
    assert kosis.update_recent(base, monthly([1.0, 2.0], "2026-09")) is base   # 새 달이 없으면 ECOS 유지
    assert kosis.update_recent(base, monthly([1.0], "2026-12")) is base        # 빈 달이 생기면 잇지 않음
    assert kosis.update_recent(base, None) is base


def test_spread_monthly_average_and_last_date():
    idx = pd.to_datetime(["2026-11-30", "2026-12-01", "2026-12-14"])
    sp = analysis.spread(pd.Series([3.9, 3.8, 3.6], idx), pd.Series([3.7, 3.7, 3.7], idx))
    assert sp.last_date == pd.Timestamp("2026-12-14")
    assert sp.monthly.loc["2026-12-01"] == pytest.approx(0.0)
    assert sp.monthly.loc["2026-11-01"] == pytest.approx(0.2)


def test_divergence():
    a = monthly([1, 2, 3, 2])
    b = monthly([1, 2, 1, 2])
    assert analysis.divergence(a, b).tolist() == [False, True, True]


# ---------- 조업일수 / 수출 ----------
def test_working_days_feb_2026():
    # 2026년 2월: 평일 20일 중 설 연휴(16~18일) 3일 제외 = 17, 토요일 4일(설 당일 아님) × 0.5 = 2
    assert exports.working_days(2026, 2) == pytest.approx(19.0)


def test_build_exports_converts_units_and_daily_avg():
    total = monthly([52_000_000.0, 60_000_000.0], "2026-10")  # 천 달러
    df = exports.build_exports(total)
    assert df.loc["2026-10-01", "total"] == pytest.approx(520.0)
    assert df.loc["2026-11-01", "daily_avg"] == pytest.approx(600.0 / exports.working_days(2026, 11))
    assert exports.build_exports(None).empty


def test_sector_yoy_and_share():
    semis = pd.Series([10_000_000.0, 15_000_000.0], index=pd.to_datetime(["2025-10-01", "2026-10-01"]))
    cars = pd.Series([5_000_000.0], index=pd.to_datetime(["2026-10-01"]))
    df = exports.build_sector_exports({"중화학": semis, "경공업": cars}).set_index(["month", "sector"])
    row = df.loc[(pd.Timestamp("2026-10-01"), "중화학")]
    assert row["value"] == pytest.approx(150.0)
    assert row["yoy"] == pytest.approx(0.5)
    assert row["share"] == pytest.approx(0.75)


# ---------- 외부 데이터 파싱 ----------
class FakeResp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, pages):
        self.pages, self.urls = list(pages), []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return FakeResp(self.pages.pop(0))


def test_ecos_fetch_parses_quarters():
    body = {"StatisticSearch": {"list_total_count": 2, "row": [
        {"TIME": "2026Q2", "DATA_VALUE": "1.5"}, {"TIME": "2026Q3", "DATA_VALUE": "2.0"}]}}
    s = ecos.fetch(SERIES["gdp_yoy"], "KEY", date(2026, 12, 18), FakeSession([body]))
    assert list(s.index) == [pd.Timestamp("2026-04-01"), pd.Timestamp("2026-07-01")]
    assert s.tolist() == [1.5, 2.0]


def test_ecos_fetch_raises_on_error():
    body = {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}
    with pytest.raises(ecos.EcosError):
        ecos.fetch(SERIES["cli_cycle"], "BAD", date(2026, 12, 18), FakeSession([body]))


def test_fred_csv_skips_missing():
    s = fred.parse_csv("observation_date,T10Y3M\n2026-12-15,0.45\n2026-12-16,.\n", "T10Y3M")
    assert s.tolist() == [0.45]


# ---------- 경보 ----------
def test_signals():
    d = {
        "kr_spread_m": monthly([0.6, 0.5, 0.3, -0.05]),
        "us_hy_oas": monthly([5.3]),
        "kospi_gap": monthly([0.2]),
        "kospi_fit": analysis.OlsResult(a=4.5, b=1.0, r2=0.9, n=100, resid_std=0.15),
        "cli_cycle": monthly([103, 102, 101, 100]),
    }
    titles = [s.title for s in signals.evaluate(d)]
    assert "한국 장단기 금리차 역전" in titles
    assert "미국 신용스프레드 경계 수준 돌파" in titles
    assert "코스피 고평가 구간" in titles
    assert "선행지수 3개월 연속 하락" in titles
    assert any(t.startswith("금리차 1개월간") for t in titles)


# ---------- 시장금리 vs 기준금리 ----------
def test_exp_trend_recovers_decay_and_extends():
    s = monthly(5.0 * np.exp(-0.01 * np.arange(60)))
    t = analysis.exp_trend(s, extend_months=12)
    assert len(t) == 72
    assert t.iloc[-1] == pytest.approx(5.0 * np.exp(-0.01 * 71))


def test_level_comparison():
    lv = analysis.level_comparison(monthly([3.5, 3.6]), monthly([2.8, 2.9]), "2020-01", "2020-02")
    assert lv["diff"] == pytest.approx(0.7)
    assert lv["ratio"] == pytest.approx(3.55 / 2.85)


def test_inverse_rate():
    s = analysis.inverse_rate(monthly([2.5, 1.25, 0.0]))
    assert s.tolist() == [40.0, 80.0]  # 0% 이하는 제외


def test_yahoo_parse_keeps_last_price_per_month():
    from board import yahoo
    ts = [pd.Timestamp(x, tz="America/New_York").timestamp() for x in ["2026-11-01", "2026-12-01", "2026-12-17 16:00"]]
    body = {"chart": {"result": [{"timestamp": [int(t) for t in ts],
                                  "indicators": {"quote": [{"close": [7344.7, 6974.1, 7196.6]}]}}]}}
    s = yahoo.parse_chart(body)
    assert list(s.index) == [pd.Timestamp("2026-11-01"), pd.Timestamp("2026-12-01")]
    assert s.tolist() == [7344.7, 7196.6]


# ---------- OECD 선행지수, 수출 증가율, HP 추세, 시가총액 비율 ----------
def test_hp_filter_keeps_linear_trend():
    s = monthly(100 + 2.0 * np.arange(60))
    assert analysis.hp_filter(s, 14_400).to_numpy() == pytest.approx(s.to_numpy())
    df = analysis.trend_gap(s * np.r_[np.ones(59), 1.2], 14_400)
    assert df["gap"].iloc[-1] > 0.1  # 마지막 달 급등 → 추세 위로 이탈


def test_yoy_ma3():
    total = monthly([100.0] * 12 + [110.0, 120.0, 130.0])
    assert analysis.yoy_ma3(total).tolist() == pytest.approx([20.0])


def test_cap_to_m2_units():
    # 시가총액 천 원, M2 십억 원: 2,900조 원(= 2.9e12 천 원) / 5,000조 원 = 58%
    r = analysis.cap_to_m2(monthly([2_900e9]), monthly([5_000_000.0]))
    assert r.tolist() == pytest.approx([58.0])


def test_buffett_uses_trailing_four_quarters():
    gdp = pd.Series([100.0, 100.0, 100.0, 100.0, 200.0],
                    index=pd.date_range("2025-01", periods=5, freq="QS"))
    cap = monthly([400e6, 400e6, 600e6, 600e6], start="2025-10")  # 2025.10 ~ 2026.01
    b = analysis.buffett(cap, gdp)
    assert b.tolist() == pytest.approx([100.0, 100.0, 150.0, 120.0])


def test_extend_and_estimate_latest():
    kospi = analysis.extend_with(monthly([5000.0, 5200.0]), monthly([5100.0, 5300.0, 4680.0]))
    assert kospi.tolist() == [5000.0, 5200.0, 4680.0]
    ratio, est = analysis.estimate_latest(monthly([100.0, 104.0]), kospi)
    assert est == pd.Timestamp("2020-03-01")
    assert ratio.iloc[-1] == pytest.approx(104.0 * 4680 / 5200)


def test_long_average_excludes_current_year():
    s = monthly([50.0] * 12 + [150.0] * 3, start="2025-01")
    assert analysis.long_average(s, "2005-01") == pytest.approx(50.0)


def test_oecd_parse_csv():
    from board import oecd
    text = ("DATAFLOW,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
            "X,KOR,2026-11,101.28\nX,KOR,2026-10,101.59\n")
    s = oecd.parse_csv(text, "KOR")
    assert list(s.index) == [pd.Timestamp("2026-10-01"), pd.Timestamp("2026-11-01")]
    assert s.tolist() == [101.59, 101.28]


def test_yahoo_parse_seoul_timezone():
    from board import yahoo
    ts = [pd.Timestamp(x, tz="Asia/Seoul").timestamp() for x in ["2026-11-01", "2026-12-01"]]
    body = {"chart": {"result": [{"timestamp": [int(t) for t in ts],
                                  "indicators": {"quote": [{"close": [5150.5, 5173.4]}]}}]}}
    s = yahoo.parse_chart(body, "Asia/Seoul")
    assert list(s.index) == [pd.Timestamp("2026-11-01"), pd.Timestamp("2026-12-01")]


def test_kim_signals():
    hp_close = monthly(np.r_[100 + np.arange(40.0), 100.0])
    d = {
        "oecd_cli_kor": monthly([101.9, 101.6, 101.3]),
        "export_yoy_ma3": monthly([60.0, 80.0, 75.0]),
        "kospi_hp": analysis.trend_gap(hp_close, 14_400),
        "cap_m2": monthly([55.0] * 12 + [58.0], start="2024-01"),
    }
    titles = [s.title for s in signals.kim_signals(d)]
    assert any(t.startswith("OECD 한국 선행지수 2개월 연속 하락") for t in titles)
    assert "수출 증가율(3개월 평균) 정점 통과 가능성" in titles
    assert any(t.startswith("코스피가 HP 추세 아래로") for t in titles)
    assert any(t.startswith("시가총액/M2 비율 60% 이하") for t in titles)


def test_signals_are_tagged_by_region():
    d = {"us_hy_oas": monthly([5.3]), "kr_spread_m": monthly([-0.1])}
    regions = {s.title: s.region for s in signals.evaluate(d)}
    assert regions["미국 신용스프레드 경계 수준 돌파"] == signals.US
    assert regions["한국 장단기 금리차 역전"] == signals.KR


# ---------- 그래프 내보내기 ----------
def test_export_numbering_names_and_files():
    import io
    import zipfile

    import plotly.graph_objects as go
    from PIL import Image

    from board import export
    fig = go.Figure()
    charts = export.number_duplicates([export.Chart(("한국", "장단기 금리차"), fig),
                                       export.Chart(("한국", "장단기 금리차"), fig),
                                       export.Chart(("미국", "신용스프레드"), fig)])
    assert [c.title for c in charts] == ["한국 › 장단기 금리차 (1)", "한국 › 장단기 금리차 (2)", "미국 › 신용스프레드"]
    assert export.safe_name("한국 › 시가총액 / M2") == "한국_시가총액M2"
    assert export.for_export(charts[0]).layout.title.text == "한국 › 장단기 금리차 (1)"

    buf = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(buf, format="PNG")
    pngs = [buf.getvalue()] * 3
    assert export.to_pdf(pngs).startswith(b"%PDF")
    names = zipfile.ZipFile(io.BytesIO(export.to_zip(charts, pngs))).namelist()
    assert names[0] == "01_한국_장단기금리차(1).png" and len(names) == 3


# ---------- 금 적정가 ----------
def test_gold_badge_edges():
    from board import gold
    assert [gold.badge(v) for v in (-10, -9.9, 10, 10.1, 20, 20.1)] == \
        ["저평가", "중립", "중립", "다소 고평가", "다소 고평가", "고평가"]


def test_yahoo_daily_drops_unfinished_day():
    from board import yahoo
    days = ["2026-12-24 09:30", "2026-12-28 00:00", "2026-12-29 00:00"]
    ts = [int(pd.Timestamp(x, tz="America/New_York").timestamp()) for x in days]
    body = {"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": [1.0, 2.0, 3.0]}]}}]}}
    before = yahoo.parse_daily(body, pd.Timestamp("2026-12-29 10:00"))
    assert list(before.index) == [pd.Timestamp("2026-12-24"), pd.Timestamp("2026-12-28")]
    after = yahoo.parse_daily(body, pd.Timestamp("2026-12-29 17:30"))
    assert after.iloc[-1] == 3.0


def test_gold_monthly_frame_carries_cpi_and_recovers_ols():
    from board import gold
    rng = np.random.default_rng(3)
    days = pd.bdate_range("2000-01-03", "2024-03-15")
    dxy = pd.Series(np.exp(rng.normal(np.log(95), 0.05, len(days))), days)
    us10y = pd.Series(rng.uniform(1, 6, len(days)), days)
    months = pd.date_range("2000-01-01", "2024-01-01", freq="MS")  # 2024년 2·3월 CPI는 미발표
    cpi = pd.Series(np.linspace(170, 310, len(months)), months)
    true = {"const": -4.0, "ln_cpi": 3.2, "ln_dxy": -1.4, "us10y": -0.12}
    cpi_d = cpi.reindex(days.to_period("M").to_timestamp()).ffill().to_numpy()
    g = pd.Series(np.exp(true["const"] + true["ln_cpi"] * np.log(cpi_d) + true["ln_dxy"] * np.log(dxy)
                         + true["us10y"] * us10y), days)
    m = gold.monthly_frame(g, dxy, us10y, cpi)
    assert m.index[-1] == pd.Timestamp("2024-03-01")
    assert m["cpi_provisional"].iloc[-2:].all() and not m["cpi_provisional"].iloc[:-2].any()
    assert m["cpi"].iloc[-1] == pytest.approx(310)
    ols = gold.fit_ols(m)
    # 월평균의 로그는 로그의 평균과 조금 달라 근사로만 맞는다
    assert ols["ln_cpi"] == pytest.approx(3.2, abs=0.1) and ols["us10y"] == pytest.approx(-0.12, abs=0.02)
    m = gold.add_fair(m, ols)
    assert (m["fair_low"] <= m["fair_high"]).all()
    s = gold.spot(m, g, dxy, us10y, cpi, ols)
    assert s.asof == days[-1] and s.cpi_carried and s.cpi_asof == pd.Timestamp("2024-01-01")
    assert abs(s.gap_ols) < 5


def test_gold_signal_region_and_split():
    from types import SimpleNamespace
    sig = signals.gold_signals({"gold_spot": SimpleNamespace(gap_video=14.0, gap_ols=61.0, asof=pd.Timestamp("2026-12-28"))})
    assert len(sig) == 1 and sig[0].region == signals.GOLD and sig[0].level == signals.INFO
    assert "엇갈림" in sig[0].title
    assert signals.gold_signals({"gold_spot": SimpleNamespace(gap_video=0.0, gap_ols=5.0,
                                                               asof=pd.Timestamp("2026-12-28"))}) == []
