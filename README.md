# 경제 상황판

한국·미국 경기 선행 지표와 금 적정가를 한 화면에서 모니터링하는 Streamlit 앱입니다. 추적 지표와 계산 방법은 [INDICATORS.md](INDICATORS.md)에 있습니다.

## 처음 설정

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

`.env`의 `ECOS_API_KEY=`에 한국은행 ECOS 인증키를 넣습니다.

- 인증키는 https://ecos.bok.or.kr/api/ 에서 무료로 신청할 수 있습니다.
- 미국 지표(FRED, Yahoo Finance)와 OECD 경기선행지수는 인증키 없이 받습니다. `FRED_API_KEY`는 넣지 않아도 됩니다.

## 실행

`run.cmd`를 더블클릭하거나, 이 폴더의 터미널에서 `.\run`을 입력합니다.

- 브라우저에서 http://localhost:8501 이 자동으로 열립니다.
- 가상환경이 없으면 처음 한 번 만들고 패키지를 설치합니다.
- 끄려면 실행 창에서 Ctrl+C를 누릅니다.

## 동작 방식

- 원본에서 받은 시계열은 `data/cache/`에 저장합니다.
  - 캐시가 사이드바의 "발표 확인 주기"(기본 3시간)보다 오래되면 원본에서 다시 받습니다.
  - 받기에 실패하면 마지막 캐시를 그대로 씁니다.
- 화면은 "화면 자동 새로고침" 주기(기본 10분)마다 다시 그려집니다.
- 맨 위 경보는 [board/signals.py](board/signals.py)의 규칙으로 만듭니다. 예: 금리차 역전, 미국 하이일드 스프레드 5.2% 돌파, 코스피 괴리율이 ±1 표준편차(데이터로 계산) 초과, OECD 선행지수 연속 하락, 시가총액/M2 60% 이하, 금 괴리율 +20% 초과.

## 그래프 내보내기

사이드바의 **전체 그래프 캡처**를 누르면, 지금 화면에 그려진 모든 그래프를 이미지로 만듭니다.

- 각 탭에서 고른 기간·시차가 그대로 반영됩니다. 그래프마다 위에 탭 경로(예: 한국 › 종합 › 적정 코스피 › HP 추세 이탈)를 제목으로 넣습니다.
- 다 만들어지면 **PDF**(그래프 한 장이 한 쪽) 또는 **PNG(ZIP)** 로 받을 수 있습니다. 25개 기준 20초 안팎 걸립니다.
- 이미지는 `kaleido` 패키지가 PC에 설치된 Chrome 또는 Edge로 그립니다.
- 이미 만든 가상환경에서는 `.venv\Scripts\python -m pip install -r requirements.txt`로 `kaleido`를 한 번 설치해야 합니다.

## 데이터

모든 지표를 ECOS·FRED·Yahoo Finance·OECD에서 자동으로 받습니다. 선행지수와 제조업 생산은 ECOS에 아직 없는 최근 달을 KOSIS 경제상황판에서 보충합니다. 수출도 ECOS 「성질별 수출입」(901Y092)에서 받으며, 직접 입력하는 CSV는 없습니다.

## 테스트

`test.cmd`를 더블클릭하거나, 터미널에서 `.\test`를 입력합니다.

## 구조

| 파일 | 역할 |
|------|------|
| [app.py](app.py) | Streamlit 화면 |
| [board/config.py](board/config.py) | ECOS 통계 코드, 모델 계수, 선행 시차, 경계값 |
| [board/ecos.py](board/ecos.py), [board/fred.py](board/fred.py), [board/yahoo.py](board/yahoo.py), [board/oecd.py](board/oecd.py), [board/kosis.py](board/kosis.py) | 데이터 받기 (한국은행, 미 연준, Yahoo Finance, OECD, 국가데이터처) |
| [board/cache.py](board/cache.py) | 로컬 캐시 |
| [board/analysis.py](board/analysis.py) | 금리차, 이동평균, 시차 상관, 적정 코스피 회귀, HP 필터, 시가총액 비율 |
| [board/exports.py](board/exports.py) | 수출(ECOS) 가공, 조업일수 |
| [board/charts.py](board/charts.py) | Plotly 차트 |
| [board/signals.py](board/signals.py) | 경보 규칙 |
| [board/export.py](board/export.py) | 그래프를 PDF·PNG(ZIP)로 내보내기 |
| [board/gold.py](board/gold.py) | 금 적정가 (CPI·달러·10년물 모델 2종)와 괴리율 |
