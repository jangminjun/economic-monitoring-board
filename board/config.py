"""상황판에서 쓰는 통계 코드와 모델 상수."""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"


@dataclass(frozen=True)
class EcosSeries:
    key: str          # 캐시 파일 이름으로도 쓰임
    name: str
    stat_code: str
    cycle: str        # D, M, Q
    item_code: str
    start: str        # 가져오기 시작 시점 (주기 형식에 맞춤)


# 한국은행 ECOS 통계 코드 (2026-12 ECOS StatisticItemList로 확인)
SERIES = {
    s.key: s
    for s in [
        EcosSeries("cli_cycle", "선행지수 순환변동치", "901Y067", "M", "I16E", "200001"),
        EcosSeries("ktb_1y", "국고채 1년", "817Y002", "D", "010190000", "20000101"),
        EcosSeries("ktb_10y", "국고채 10년", "817Y002", "D", "010210000", "20000101"),
        EcosSeries("ktb_3y", "국고채 3년", "817Y002", "D", "010200000", "20000101"),
        EcosSeries("corp_aa_3y", "회사채 3년 AA-", "817Y002", "D", "010300000", "20000101"),
        EcosSeries("base_rate", "한국은행 기준금리", "722Y001", "D", "0101000", "20000101"),
        EcosSeries("nsi", "뉴스심리지수", "523Y001", "D", "A001", "20050101"),
        EcosSeries("kospi_close", "코스피 월말 종가", "901Y014", "M", "1070000", "200002"),
        EcosSeries("esi", "경제심리지수 (원계열)", "513Y001", "M", "E1000", "200301"),
        # 제조업 생산·출하·재고 (2020=100). 항목 코드는 "업종/구분", 1998년부터 받아야 2000년 초 전년동월비 평균이 나온다
        EcosSeries("mfg_prod", "제조업 생산지수 (원지수)", "901Y032", "M", "I11AC/1", "199801"),
        EcosSeries("mfg_ship_sa", "제조업 출하지수 (계절조정)", "901Y032", "M", "I11AC/4", "199801"),
        EcosSeries("mfg_inv_sa", "제조업 재고지수 (계절조정)", "901Y032", "M", "I11AC/6", "199801"),
        # 시가총액(천 원), 구M2(십억 원, 신M2 + 수익증권), 명목 GDP(십억 원, 분기)
        EcosSeries("kospi_cap", "코스피 시가총액", "901Y014", "M", "1040000", "200501"),
        EcosSeries("m2_old", "구 M2 (말잔, 원계열)", "161Y008", "M", "BBGA16", "200310"),
        EcosSeries("gdp_nominal", "명목 GDP (분기)", "200Y109", "Q", "10601", "2000Q1"),
        EcosSeries("gdp_yoy", "GDP 성장률(실질, 전년동기비)", "200Y102", "Q", "10211", "2000Q1"),
        # 수출금액 (성질별 수출입, 관세청 통관 기준, 천 달러)
        EcosSeries("export_total", "수출금액 합계", "901Y092", "M", "E100", "200001"),
        EcosSeries("export_food", "수출: 식료 및 직접소비재", "901Y092", "M", "E101", "200001"),
        EcosSeries("export_raw", "수출: 원료 및 연료", "901Y092", "M", "E102", "200001"),
        EcosSeries("export_light", "수출: 경공업품", "901Y092", "M", "E103", "200001"),
        EcosSeries("export_heavy", "수출: 중화학 공업품", "901Y092", "M", "E104", "200001"),
    ]
}

# 미국 하이일드 신용스프레드 경계 수준 (장기 평균, %)
US_HY_ALERT = 5.2

# 선행 시차 (개월)
SPREAD_LEAD_MONTHS = 1     # 장단기 금리차 → 선행지수
NSI_LEAD_MONTHS = 3        # 뉴스심리지수 → 선행지수
LEAD_CORR_SINCE = "2015-01"

# 섹터별 수출에 쓰는 ECOS 시계열 (키 → 화면 이름)
EXPORT_SECTORS = {
    "export_food": "식료 및 직접소비재",
    "export_raw": "원료 및 연료",
    "export_light": "경공업품",
    "export_heavy": "중화학 공업품",
}

# 시가총액 비율, HP 필터 기준
KIM_CAP_M2_BUY = 60.0      # 코스피 시가총액 / 구M2 (%) 가 이 아래면 본격 매수 구간
KIM_AVG_SINCE = "2005-01"  # 비율의 과거 평균은 이때부터 작년 말까지로 계산
HP_LAMBDA = 14_400         # 월간 HP 필터 평활 계수
