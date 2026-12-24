"""화면에 그린 그래프를 PNG(ZIP)나 PDF 한 파일로 내보낸다.

이미지는 kaleido가 PC에 설치된 Chrome(또는 Edge)으로 그린다. 브라우저 하나를 띄워 여러 장을 차례로 그린다.
"""
from __future__ import annotations

import asyncio
import io
import re
import zipfile
from dataclasses import dataclass

import plotly.graph_objects as go
from PIL import Image

WIDTH = 1400       # 내보낼 그래프 폭 (px)
SCALE = 2          # 해상도 배율
TITLE_SPACE = 70   # 그래프 위에 제목을 넣을 여백 (px)


@dataclass
class Chart:
    path: tuple[str, ...]   # 화면의 탭 경로, 예: ("한국", "적정 코스피", "HP 추세 이탈")
    fig: go.Figure

    @property
    def title(self) -> str:
        return " › ".join(self.path)


def number_duplicates(charts: list[Chart]) -> list[Chart]:
    """같은 탭에 그래프가 여러 개면 경로 끝에 (1), (2)… 를 붙인다."""
    counts: dict[tuple, int] = {}
    for c in charts:
        counts[c.path] = counts.get(c.path, 0) + 1
    seen: dict[tuple, int] = {}
    out = []
    for c in charts:
        if counts[c.path] > 1:
            seen[c.path] = seen.get(c.path, 0) + 1
            out.append(Chart(c.path[:-1] + (f"{c.path[-1]} ({seen[c.path]})",), c.fig))
        else:
            out.append(c)
    return out


def for_export(chart: Chart) -> go.Figure:
    """화면용 그래프를 복사해 흰 배경, 제목, 위 여백을 넣는다."""
    fig = go.Figure(chart.fig)
    top = (fig.layout.margin.t or 20) + TITLE_SPACE
    fig.update_layout(template="plotly_white", paper_bgcolor="white", plot_bgcolor="white",
                      title=dict(text=chart.title, x=0.01, xanchor="left", y=0.99, yanchor="top", font=dict(size=20)),
                      margin=dict(t=top, l=60, r=30, b=50),
                      height=(fig.layout.height or 450) + TITLE_SPACE)
    return fig


def render_png(charts: list[Chart]) -> list[bytes]:
    import kaleido  # 무거워서 실제로 내보낼 때만 불러온다

    async def run():
        out = []
        async with kaleido.Kaleido(n=1) as k:
            for c in charts:
                fig = for_export(c)
                opts = dict(format="png", width=WIDTH, height=fig.layout.height, scale=SCALE)
                out.append(await k.calc_fig(fig, opts=opts))
        return out

    return asyncio.run(run())


def safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "", text).replace(" › ", "_").replace(" ", "")


def to_zip(charts: list[Chart], pngs: list[bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (c, png) in enumerate(zip(charts, pngs), 1):
            z.writestr(f"{i:02d}_{safe_name(c.title)}.png", png)
    return buf.getvalue()


def to_pdf(pngs: list[bytes]) -> bytes:
    """그래프 한 장을 PDF 한 쪽으로."""
    pages = [Image.open(io.BytesIO(p)).convert("RGB") for p in pngs]
    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:], resolution=200)
    return buf.getvalue()
