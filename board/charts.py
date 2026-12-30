"""Plotly 차트. 단위가 다른 두 지표는 두 축을 한 차트에 겹치지 않고,
x축을 공유하는 위아래 패널로 나누거나 표준화(z-score)해서 한 축에 그린다.
예외: cli_vs_market_rate 는 참고 자료의 화면을 그대로 옮긴 것이라 좌우 두 축을 쓴다."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .analysis import zscore

# dataviz 기본 팔레트 (라이트 모드 기준, 순서 고정)
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = (
    "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
GRID = "rgba(128,128,128,0.18)"
BASELINE = "rgba(128,128,128,0.7)"
SHADE = "rgba(220,60,61,0.12)"  # 역전 구간 (status critical 계열, 연하게)


def _layout(fig: go.Figure, height: int, title: str | None = None) -> go.Figure:
    fig.update_layout(
        height=height, title=title, hovermode="x unified",
        margin=dict(l=10, r=10, t=50 if title else 20, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        font=dict(family="system-ui, -apple-system, 'Segoe UI', 'Malgun Gothic', sans-serif"),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def _line(x, y, name, color, **kw):
    return go.Scatter(x=x, y=y, name=name, mode="lines", line=dict(color=color, width=2), **kw)


def _negative_spans(s: pd.Series) -> list[tuple]:
    """값이 0 미만인 연속 구간 (시작, 끝)."""
    spans, start, prev = [], None, None
    for t, v in s.items():
        if v < 0 and start is None:
            start = t
        elif v >= 0 and start is not None:
            spans.append((start, prev))
            start = None
        prev = t
    if start is not None:
        spans.append((start, prev))
    return spans


def _shade_inversions(fig, s: pd.Series, row=None, col=None):
    for a, b in _negative_spans(s):
        fig.add_vrect(x0=a, x1=b, fillcolor=SHADE, line_width=0, layer="below", row=row, col=col)


# ---------- 0. 선행지수 순환변동치 ----------
def cli_chart(cli: pd.Series) -> go.Figure:
    fig = go.Figure(_line(cli.index, cli, "선행지수 순환변동치", BLUE, hovertemplate="%{y:.1f}"))
    fig.add_hline(y=100, line=dict(color=BASELINE, dash="dot", width=1))
    fig.update_layout(showlegend=False)
    return _layout(fig, 320)


# ---------- 17. 재고율지수 ----------
def inventory_chart(ratio: pd.Series, prod_ma3: pd.Series | None, since: str) -> go.Figure:
    """위: 제조업 재고율지수 / 아래: 제조업 생산 전년동월비 3개월 평균."""
    rows = 2 if prod_ma3 is not None else 1
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=("제조업 재고율지수 (재고 ÷ 출하 × 100)",
                                        "제조업 생산 증가율 3개월 이동평균 (전년동월비, %)")[:rows])
    r = ratio[ratio.index >= since]
    fig.add_trace(_line(r.index, r, "재고율지수", RED, hovertemplate="%{y:.1f}"), 1, 1)
    fig.add_hline(y=100, line=dict(color=BASELINE, dash="dot", width=1), row=1, col=1)
    if prod_ma3 is not None:
        p = prod_ma3[prod_ma3.index >= since]
        fig.add_trace(_line(p.index, p, "제조업 생산 증가율 3개월 평균", GREEN, hovertemplate="%{y:+.1f}%"), 2, 1)
        fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=2, col=1)
        fig.update_yaxes(ticksuffix="%", row=2, col=1)
    fig.update_layout(showlegend=False)
    return _layout(fig, 560 if rows == 2 else 320)


# ---------- 18. 경제심리지수 ----------
def esi_vs_cli(esi: pd.Series, cli: pd.Series, since: str) -> go.Figure:
    """경제심리지수와 선행지수 순환변동치를 표준화해 한 축에 겹친다. 마우스를 올리면 원래 값."""
    fig = go.Figure()
    for s, name, color in [(cli, "선행지수 순환변동치", BLUE), (esi, "경제심리지수", GREEN)]:
        s = s[s.index >= since]
        fig.add_trace(_line(s.index, zscore(s), name, color, customdata=s, hovertemplate="%{customdata:.1f}"))
    fig.add_hline(y=0, line=dict(color=BASELINE, dash="dot", width=1))
    fig.update_yaxes(title_text="z-score (표준화)")
    return _layout(fig, 420)


# ---------- 19. 시장금리와 선행지수 ----------
def cli_vs_market_rate(cli: pd.Series, rate_m: pd.Series, since: str) -> go.Figure:
    """선행지수 순환변동치(좌)와 국고채 3년 월평균(우). 축은 96~106, 0~5%가 기본이고 값이 벗어나면 넓힌다."""
    c, r = cli[cli.index >= since], rate_m[rate_m.index >= since]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(_line(c.index, c, "선행지수 순환변동치 (좌)", RED, hovertemplate="%{y:.1f}"), secondary_y=False)
    fig.add_trace(_line(r.index, r, "국고채 3년 (우, %)", GREEN, hovertemplate="%{y:.2f}%"), secondary_y=True)
    _layout(fig, 460)
    fig.update_yaxes(range=[min(96, c.min() - 0.5), max(106, c.max() + 0.5)], tickformat=".1f",
                     tickfont_color=RED, secondary_y=False)
    fig.update_yaxes(range=[min(0, r.min() - 0.2), max(5, r.max() + 0.2)], tickformat=".1f", ticksuffix="%",
                     tickfont_color=GREEN, showgrid=False, secondary_y=True)
    return fig


# ---------- 2. 장단기 금리차 ----------
def spread_vs_cli(spread_m: pd.Series, cli: pd.Series, since: str, lead: int) -> go.Figure:
    """위: 선행지수 순환변동치 / 아래: 금리차. 금리차를 lead 개월 앞당긴 선을 위 패널에 표준화해 겹침."""
    cli = cli[cli.index >= since]
    sp = spread_m[spread_m.index >= since]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.55, 0.45],
                        subplot_titles=(f"선행지수 순환변동치 vs 금리차 {lead}개월 선행 (표준화)", "장단기 금리차 (%p, 월평균)"))
    shifted = spread_m.shift(lead, freq="MS")
    shifted = shifted[shifted.index >= since]
    fig.add_trace(_line(cli.index, zscore(cli), "선행지수 순환변동치", BLUE,
                        customdata=cli, hovertemplate="%{customdata:.1f}"), 1, 1)
    fig.add_trace(_line(shifted.index, zscore(shifted), f"금리차 ({lead}개월 앞당김)", ORANGE,
                        customdata=shifted, hovertemplate="%{customdata:.2f}%p"), 1, 1)
    fig.add_trace(_line(sp.index, sp, "장단기 금리차", ORANGE, showlegend=False, hovertemplate="%{y:.2f}%p"), 2, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, dash="dot", width=1), row=2, col=1)
    _shade_inversions(fig, sp, 2, 1)
    fig.update_yaxes(title_text="z-score", row=1, col=1)
    fig.update_yaxes(title_text="%p", row=2, col=1)
    return _layout(fig, 560)


def spread_vs_gdp(spread_q: pd.Series, gdp: pd.Series, since: str) -> go.Figure:
    gdp = gdp[gdp.index >= since]
    sp = spread_q[spread_q.index >= since]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=("GDP 성장률 (실질, 전년동기비 %)", "장단기 금리차 (%p, 분기평균)"))
    fig.add_trace(go.Bar(x=gdp.index, y=gdp, name="GDP 성장률", marker_color=AQUA, hovertemplate="%{y:.1f}%"), 1, 1)
    fig.add_trace(_line(sp.index, sp, "장단기 금리차", ORANGE, hovertemplate="%{y:.2f}%p"), 2, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=1, col=1)
    fig.add_hline(y=0, line=dict(color=BASELINE, dash="dot", width=1), row=2, col=1)
    _shade_inversions(fig, sp, 2, 1)
    return _layout(fig, 480)


def lead_corr_chart(table: pd.DataFrame, unit: str, highlight: set[int]) -> go.Figure:
    colors = [ORANGE if k in highlight else "rgba(128,128,128,0.45)" for k in table["lag"]]
    fig = go.Figure(go.Bar(x=table["lag"], y=table["corr"], marker_color=colors,
                           text=[f"{c:.2f}" if (len(table) <= 19 or k in highlight) else "" for k, c in zip(table["lag"], table["corr"])],
                           textposition="outside",
                           customdata=table["n"], hovertemplate=f"%{{x}}{unit} 선행<br>상관계수 %{{y:.2f}}<br>표본 %{{customdata}}개<extra></extra>"))
    fig.update_xaxes(title_text=f"선행 시차 ({unit})", dtick=1 if len(table) <= 13 else 2 if len(table) <= 25 else 6)
    fig.update_yaxes(range=[min(0, table["corr"].min() - 0.15), max(0.1, table["corr"].max() + 0.15)])
    fig.update_layout(showlegend=False)
    return _layout(fig, 280)


# ---------- 3. 뉴스심리지수 ----------
def nsi_vs_cli(nsi_ma3: pd.Series, cli: pd.Series, lead: int, since: str, diverge: pd.Series) -> go.Figure:
    nsi = nsi_ma3.shift(lead, freq="MS")
    nsi, cli = nsi[nsi.index >= since], cli[cli.index >= since]
    fig = go.Figure()
    for t in diverge[diverge & (diverge.index >= since)].index:
        fig.add_vrect(x0=t - pd.Timedelta(days=14), x1=t + pd.Timedelta(days=14),
                      fillcolor="rgba(128,128,128,0.12)", line_width=0, layer="below")
    fig.add_trace(_line(cli.index, zscore(cli), "선행지수 순환변동치", BLUE, customdata=cli, hovertemplate="%{customdata:.1f}"))
    label = "뉴스심리지수 3개월 이동평균" + (f" ({lead}개월 앞당김)" if lead else "")
    fig.add_trace(_line(nsi.index, zscore(nsi), label, VIOLET, customdata=nsi, hovertemplate="%{customdata:.1f}"))
    fig.add_hline(y=0, line=dict(color=BASELINE, dash="dot", width=1))
    fig.update_yaxes(title_text="z-score (표준화)")
    return _layout(fig, 420)


# ---------- 4. 적정 코스피 ----------
def kospi_fair_chart(kospi: pd.Series, fair: pd.Series, gap: pd.Series, export: pd.Series) -> go.Figure:
    idx = gap.index
    k, f, e = kospi.reindex(idx), fair.reindex(idx), export.reindex(idx)
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=[0.55, 0.2, 0.25],
                        subplot_titles=("코스피 월말 종가 vs 적정 코스피", "괴리율", "일평균 수출 (억 달러)"))
    fig.add_trace(_line(idx, f, "적정 코스피", AQUA, hovertemplate="%{y:,.0f}"), 1, 1)
    fig.add_trace(_line(idx, k, "코스피 월말 종가", BLUE, fill="tonexty", fillcolor="rgba(37,125,224,0.10)",
                        hovertemplate="%{y:,.0f}"), 1, 1)
    fig.add_trace(go.Bar(x=idx, y=gap * 100, name="괴리율", showlegend=False,
                         marker_color=[RED if g > 0 else BLUE for g in gap],
                         hovertemplate="%{y:+.1f}%"), 2, 1)
    fig.add_trace(go.Bar(x=idx, y=e, name="일평균 수출", marker_color=GREEN, showlegend=False,
                         hovertemplate="%{y:.1f}억 달러"), 3, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=2, col=1)
    fig.update_yaxes(ticksuffix="%", row=2, col=1)
    fig.update_yaxes(tickformat=",", row=1, col=1)
    return _layout(fig, 640)


# ---------- 5. 미국 장단기 금리차 ----------
def us_spread_chart(us_daily: pd.Series, kr_monthly: pd.Series | None, since: str) -> go.Figure:
    us = us_daily[us_daily.index >= since]
    fig = go.Figure(_line(us.index, us, "미국 10년 − 3개월 (일별)", MAGENTA, hovertemplate="%{y:.2f}%p"))
    if kr_monthly is not None:
        kr = kr_monthly[kr_monthly.index >= since]
        fig.add_trace(_line(kr.index, kr, "한국 10년 − 1년 (월평균)", ORANGE, hovertemplate="%{y:.2f}%p"))
    fig.add_hline(y=0, line=dict(color=BASELINE, dash="dot", width=1))
    _shade_inversions(fig, us.resample("W").mean().dropna())
    fig.update_yaxes(ticksuffix="%p")
    return _layout(fig, 420)


# ---------- 6. 신용스프레드 ----------
def credit_spread_chart(daily: pd.Series, since: str) -> go.Figure:
    full_mean, full_std = daily.mean(), daily.std()
    d = daily[daily.index >= since]
    m = d.resample("MS").mean()
    fig = go.Figure()
    fig.add_hrect(y0=full_mean - full_std, y1=full_mean + full_std, fillcolor="rgba(128,128,128,0.10)", line_width=0)
    fig.add_hline(y=full_mean, line=dict(color=BASELINE, dash="dot", width=1),
                  annotation_text=f"장기 평균 {full_mean:.2f}%p", annotation_position="top left")
    fig.add_trace(_line(d.index, d, "일별", "rgba(37,125,224,0.35)", hovertemplate="%{y:.3f}%p"))
    fig.add_trace(_line(m.index, m, "월평균", BLUE, hovertemplate="%{y:.3f}%p"))
    fig.update_yaxes(ticksuffix="%p")
    return _layout(fig, 400)


# ---------- 7. 미국 신용스프레드 ----------
def us_hy_chart(daily: pd.Series, alert: float) -> go.Figure:
    fig = go.Figure(_line(daily.index, daily, "미국 하이일드 스프레드", BLUE, hovertemplate="%{y:.2f}%"))
    fig.add_hline(y=alert, line=dict(color=RED, dash="dash", width=1.5),
                  annotation_text=f"경계 {alert}% (장기 평균)", annotation_position="top left")
    top = max(alert + 0.5, float(daily.max()) + 0.3)
    fig.add_hrect(y0=alert, y1=top, fillcolor=SHADE, line_width=0, layer="below")
    fig.update_yaxes(ticksuffix="%", range=[max(0, float(daily.min()) - 0.5), top])
    fig.update_layout(showlegend=False)
    return _layout(fig, 380)


# ---------- 8. 시장금리 vs 기준금리 ----------
def market_vs_base_chart(market_m: pd.Series, base_m: pd.Series, trend: pd.Series, since: str) -> go.Figure:
    m, b, t = (x[x.index >= since] for x in (market_m, base_m, trend))
    last = market_m.index[-1]
    fig = go.Figure()
    fig.add_trace(_line(m.index, m, "국고채 3년", GREEN, hovertemplate="%{y:.2f}%"))
    fig.add_trace(go.Scatter(x=b.index, y=b, name="기준금리", mode="lines", line=dict(color=RED, width=2, shape="hv"),
                             hovertemplate="%{y:.2f}%"))
    fig.add_trace(go.Scatter(x=t[t.index <= last].index, y=t[t.index <= last], name="국고채 3년 추세", mode="lines",
                             line=dict(color=BLUE, width=1.5, dash="dash"), hovertemplate="%{y:.2f}%"))
    ahead = t[t.index >= last]
    if len(ahead) > 1:
        fig.add_trace(go.Scatter(x=ahead.index, y=ahead, name="추세 연장", mode="lines", showlegend=False,
                                 line=dict(color=BLUE, width=1.5, dash="dot"), hovertemplate="%{y:.2f}%"))
    fig.update_yaxes(ticksuffix="%", rangemode="tozero")
    return _layout(fig, 460)


# ---------- 9. 금리와 주가 ----------
def rate_vs_stock_chart(rate_m: pd.Series, stock: pd.Series, since: str,
                        stock_name: str = "코스피", rate_name: str = "국고채 10년") -> go.Figure:
    """금리와 주가를 한 그래프에 겹친다. 단위가 달라 둘 다 표준화하고, 마우스를 올리면 원래 값을 보여 준다."""
    r, k = rate_m[rate_m.index >= since], stock[stock.index >= since]
    fig = go.Figure()
    fig.add_trace(_line(r.index, zscore(r), f"{rate_name} 금리", GREEN, customdata=r, hovertemplate="%{customdata:.2f}%"))
    fig.add_trace(_line(k.index, zscore(k), stock_name, RED, customdata=k, hovertemplate="%{customdata:,.0f}"))
    fig.update_yaxes(title_text="z-score (표준화)")
    return _layout(fig, 460)


def inverse_rate_lead_chart(inv_m: pd.Series, kospi: pd.Series, shift: int, since: str,
                            stock_name: str = "코스피", rate_name: str = "국고채 10년") -> go.Figure:
    """금리 역수×100 을 shift 개월 뒤로 밀어 코스피와 겹친다. 단위가 달라 둘 다 표준화해 한 축에 그린다.

    밀린 선은 마지막 금리 시점 이후 shift 개월까지 이어지며, 그 구간을 점선으로 구분한다.
    """
    moved = inv_m.shift(shift, freq="MS")
    moved, k = moved[moved.index >= since], kospi[kospi.index >= since]
    z_inv, z_k = zscore(moved), zscore(k)
    last_k = k.index[-1]
    past, future = z_inv[z_inv.index <= last_k], z_inv[z_inv.index >= last_k]
    raw_past, raw_future = moved.reindex(past.index), moved.reindex(future.index)
    fig = go.Figure()
    fig.add_trace(_line(past.index, past, f"{rate_name} 금리 역수×100 ({shift}개월 이동)", GREEN,
                        customdata=raw_past, hovertemplate="%{customdata:.1f}"))
    if len(future) > 1:
        fig.add_trace(go.Scatter(x=future.index, y=future, name="이동으로 앞선 구간", mode="lines",
                                 line=dict(color=GREEN, width=2, dash="dot"),
                                 customdata=raw_future, hovertemplate="%{customdata:.1f}"))
        fig.add_vrect(x0=last_k, x1=future.index[-1], fillcolor="rgba(128,128,128,0.08)", line_width=0, layer="below")
    fig.add_trace(_line(k.index, z_k, stock_name, RED, customdata=k, hovertemplate="%{customdata:,.0f}"))
    fig.update_yaxes(title_text="z-score (표준화)")
    return _layout(fig, 460)


# ---------- 1. 수출 ----------
def exports_chart(df: pd.DataFrame, since: str | None = None) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=("일평균 수출 (억 달러)", "월 수출액 전년동월비"))
    fig.add_trace(go.Bar(x=df.index, y=df["daily_avg"], name="일평균 수출", marker_color=GREEN,
                         hovertemplate="%{y:.1f}억 달러"), 1, 1)
    yoy = df["total"].pct_change(12, fill_method=None) * 100 if "total" in df else pd.Series(dtype=float)
    if since:  # 전년동월비는 자르기 전에 계산해야 첫해도 나온다
        df, yoy = df[df.index >= since], yoy[yoy.index >= since]
    yoy = yoy.dropna()
    if not yoy.empty:
        fig.add_trace(go.Bar(x=yoy.index, y=yoy, name="전년동월비", marker_color=[BLUE if v >= 0 else RED for v in yoy],
                             hovertemplate="%{y:+.1f}%"), 2, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=2, col=1)
    fig.update_yaxes(ticksuffix="%", row=2, col=1)
    fig.update_layout(showlegend=False)
    return _layout(fig, 460)


def sector_chart(sec: pd.DataFrame, month: pd.Timestamp) -> go.Figure:
    cur = sec[sec["month"] == month].sort_values("value")
    fig = go.Figure(go.Bar(
        x=cur["value"], y=cur["sector"], orientation="h", marker_color=BLUE,
        customdata=cur[["yoy", "share"]].fillna(float("nan")) * 100,
        text=[f"{y:+.1f}%" if pd.notna(y) else "" for y in cur["yoy"]], textposition="outside",
        hovertemplate="%{y}: %{x:,.1f}억 달러<br>전년동월비 %{customdata[0]:+.1f}%<br>비중 %{customdata[1]:.1f}%<extra></extra>"))
    fig.update_layout(showlegend=False)
    return _layout(fig, max(260, 34 * len(cur) + 60))


# ---------- 11~14. OECD 선행지수, 수출 증가율, HP 추세, 시가총액 비율 ----------
def oecd_direction_chart(oecd_kor: pd.Series, oecd_g20: pd.Series | None, cli: pd.Series | None,
                         kospi: pd.Series | None, since: str) -> go.Figure:
    """위: OECD 한국·G20 선행지수와 국가데이터처 순환변동치 (모두 100 기준) / 아래: 코스피."""
    rows = 2 if kospi is not None else 1
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                        row_heights=[0.6, 0.4][:rows],
                        subplot_titles=("경기선행지수 (100 = 장기 추세)", "코스피 월말 종가")[:rows])
    k = oecd_kor[oecd_kor.index >= since]
    fig.add_trace(_line(k.index, k, "OECD 한국 선행지수", BLUE, hovertemplate="%{y:.2f}"), 1, 1)
    if oecd_g20 is not None:
        g = oecd_g20[oecd_g20.index >= since]
        fig.add_trace(_line(g.index, g, "OECD G20 선행지수", VIOLET, hovertemplate="%{y:.2f}"), 1, 1)
    if cli is not None:
        c = cli[cli.index >= since]
        fig.add_trace(_line(c.index, c, "국가데이터처 선행지수 순환변동치", "rgba(128,128,128,0.8)",
                            hovertemplate="%{y:.1f}"), 1, 1)
    fig.add_hline(y=100, line=dict(color=BASELINE, dash="dot", width=1), row=1, col=1)
    if kospi is not None:
        s = kospi[kospi.index >= since]
        fig.add_trace(_line(s.index, s, "코스피", RED, hovertemplate="%{y:,.0f}"), 2, 1)
        fig.update_yaxes(tickformat=",", row=2, col=1)
    return _layout(fig, 560 if rows == 2 else 360)


def export_ma3_chart(ma3: pd.Series, oecd_kor: pd.Series | None, lead: int, since: str) -> go.Figure:
    """수출 증가율 3개월 평균(막대)과, lead 개월 앞당긴 OECD 한국 선행지수를 표준화해 겹친다."""
    m = ma3[ma3.index >= since]
    fig = make_subplots(rows=2 if oecd_kor is not None else 1, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=("수출 증가율 3개월 이동평균 (전년동월비, %)",
                                        f"수출 증가율 vs OECD 한국 선행지수 {lead}개월 앞당김 (표준화)"))
    fig.add_trace(go.Bar(x=m.index, y=m, name="수출 증가율 3개월 평균", showlegend=False,
                         marker_color=[BLUE if v >= 0 else RED for v in m], hovertemplate="%{y:+.1f}%"), 1, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=1, col=1)
    fig.update_yaxes(ticksuffix="%", row=1, col=1)
    if oecd_kor is not None:
        o = oecd_kor.shift(lead, freq="MS")
        o = o[o.index >= since]
        fig.add_trace(_line(m.index, zscore(m), "수출 증가율 3개월 평균", BLUE, customdata=m,
                            hovertemplate="%{customdata:+.1f}%"), 2, 1)
        fig.add_trace(_line(o.index, zscore(o), f"OECD 한국 선행지수 ({lead}개월 앞당김)", ORANGE, customdata=o,
                            hovertemplate="%{customdata:.2f}"), 2, 1)
        fig.update_yaxes(title_text="z-score", row=2, col=1)
    return _layout(fig, 560 if oecd_kor is not None else 320)


def hp_gap_chart(hp: pd.DataFrame, since: str) -> go.Figure:
    """위: 코스피와 HP 추세 / 아래: 추세 이탈률 막대와 ±1 표준편차 선 (표준편차는 전체 기간)."""
    std = hp["gap"].std()
    h = hp[hp.index >= since]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.07, row_heights=[0.6, 0.4],
                        subplot_titles=("코스피와 HP 필터 추세", "추세 이탈률"))
    fig.add_trace(_line(h.index, h["trend"], "HP 추세", AQUA, hovertemplate="%{y:,.0f}"), 1, 1)
    fig.add_trace(_line(h.index, h["close"], "코스피", BLUE, hovertemplate="%{y:,.0f}"), 1, 1)
    fig.add_trace(go.Bar(x=h.index, y=h["gap"] * 100, name="추세 이탈률", showlegend=False,
                         marker_color=[RED if g > 0 else BLUE for g in h["gap"]], hovertemplate="%{y:+.1f}%"), 2, 1)
    for y, text in [(std * 100, f"+1σ {std:.1%}"), (-std * 100, f"−1σ")]:
        fig.add_hline(y=y, line=dict(color=BASELINE, dash="dash", width=1), annotation_text=text,
                      annotation_position="top left", row=2, col=1)
    fig.update_yaxes(tickformat=",", row=1, col=1)
    fig.update_yaxes(ticksuffix="%", row=2, col=1)
    return _layout(fig, 560)


def ratio_chart(s: pd.Series, avg: float, since: str, name: str, est_from: pd.Timestamp | None = None,
                buy: float | None = None, std: float | None = None) -> go.Figure:
    """시가총액 비율 (%). 과거 평균선, 매수 기준선, 마지막 추정치를 함께 표시한다."""
    s = s[s.index >= since]
    actual = s[s.index != est_from] if est_from is not None else s
    fig = go.Figure()
    if std is not None:
        fig.add_hrect(y0=avg - std, y1=avg + std, fillcolor="rgba(128,128,128,0.10)", line_width=0)
    fig.add_hline(y=avg, line=dict(color=BASELINE, dash="dot", width=1),
                  annotation_text=f"과거 평균 {avg:.1f}%", annotation_position="top left")
    if buy is not None:
        fig.add_hline(y=buy, line=dict(color=GREEN, dash="dash", width=1.5),
                      annotation_text=f"매수 기준 {buy:.0f}%", annotation_position="bottom left")
    fig.add_trace(_line(actual.index, actual, name, BLUE, hovertemplate="%{y:.1f}%"))
    if est_from is not None and est_from in s.index:
        prev = actual.index[-1]
        fig.add_trace(go.Scatter(x=[prev, est_from], y=[actual.iloc[-1], s.loc[est_from]], name="추정 (코스피 반영)",
                                 mode="lines+markers", line=dict(color=BLUE, width=2, dash="dot"),
                                 marker=dict(size=[0, 9], symbol="circle-open"), hovertemplate="%{y:.1f}%"))
    fig.update_yaxes(ticksuffix="%")
    return _layout(fig, 400)


# ---------- 금 적정가 ----------
GOLD = "#c99700"  # 금색 (팔레트 노랑보다 약간 어둡게, 흰 배경 대비용)


def gold_fair_chart(m: pd.DataFrame, since: str) -> go.Figure:
    """위: 금 월평균, 두 모델 적정가와 그 사이 범위 / 아래: 괴리율과 배지 경계선."""
    m = m[m.index >= since]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.07, row_heights=[0.62, 0.38],
                        subplot_titles=("금 월평균과 모델 적정가 (달러/온스)", "괴리율"))
    fig.add_trace(go.Scatter(x=m.index, y=m["fair_low"], mode="lines", line=dict(width=0), showlegend=False,
                             hoverinfo="skip"), 1, 1)
    fig.add_trace(go.Scatter(x=m.index, y=m["fair_high"], mode="lines", line=dict(width=0), name="두 모델의 범위",
                             fill="tonexty", fillcolor="rgba(37,125,224,0.15)", hoverinfo="skip"), 1, 1)
    fig.add_trace(_line(m.index, m["fair_video"], "적정가 (영상식)", BLUE, hovertemplate="$%{y:,.0f}"), 1, 1)
    fig.add_trace(go.Scatter(x=m.index, y=m["fair_ols"], name="적정가 (2000~2023 고정 OLS)", mode="lines",
                             line=dict(color=BLUE, width=2, dash="dash"), hovertemplate="$%{y:,.0f}"), 1, 1)
    fig.add_trace(go.Scatter(x=m.index, y=m["gold"], name="금 월평균", mode="lines",
                             line=dict(color=GOLD, width=2.5), hovertemplate="$%{y:,.0f}"), 1, 1)
    fig.add_trace(_line(m.index, m["gap_video"], "괴리율 (영상식)", ORANGE, hovertemplate="%{y:+.1f}%"), 2, 1)
    fig.add_trace(go.Scatter(x=m.index, y=m["gap_ols"], name="괴리율 (고정 OLS)", mode="lines",
                             line=dict(color=ORANGE, width=1.5, dash="dash"), hovertemplate="%{y:+.1f}%"), 2, 1)
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1), row=2, col=1)
    for y, text, pos in [(-10, "저평가 −10%", "bottom left"), (10, "+10%", "bottom left"), (20, "고평가 +20%", "top left")]:
        fig.add_hline(y=y, line=dict(color=BASELINE, dash="dot", width=1), annotation_text=text,
                      annotation_position=pos, annotation_font_size=11, row=2, col=1)
    fig.update_yaxes(tickprefix="$", tickformat=",", row=1, col=1)
    fig.update_yaxes(ticksuffix="%", row=2, col=1)
    _layout(fig, 640)
    # 범례가 위 패널 제목과 겹치지 않게 한 줄 더 띄우고, 채우기 때문에 뒤집히는 순서를 바로잡는다
    fig.update_layout(margin=dict(t=70), legend=dict(y=1.08, traceorder="normal"))
    return fig


def gold_sp_dxy_chart(m: pd.DataFrame, since: str) -> go.Figure:
    """위: 금 ÷ S&P500 / 아래: 달러 인덱스 (월평균)."""
    m = m[m.index >= since]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.55, 0.45],
                        subplot_titles=("금 ÷ S&P500", "달러 인덱스"))
    if "gold_to_sp500" in m:
        fig.add_trace(_line(m.index, m["gold_to_sp500"], "금 ÷ S&P500", GOLD, hovertemplate="%{y:.3f}"), 1, 1)
    fig.add_trace(_line(m.index, m["dxy"], "달러 인덱스", VIOLET, hovertemplate="%{y:.2f}"), 2, 1)
    fig.update_layout(showlegend=False)
    return _layout(fig, 520)
