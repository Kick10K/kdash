"""Additional U.S.-listed funds for the weekly industry and theme view."""

from typing import NamedTuple


class ThemeFund(NamedTuple):
    ticker: str
    name: str
    sector: str
    issuer: str
    exposure: str
    related: tuple[str, ...] = ()


# Existing broad sectors and industries come from us_mmt. Choose one primary
# fund per additional exposure, favoring larger issuers for comparable funds.
THEMES = (
    ThemeFund("IHAK", "사이버보안", "정보기술", "iShares", "글로벌 주식"),
    ThemeFund("CLOU", "클라우드 컴퓨팅", "정보기술", "Global X", "글로벌 주식"),
    ThemeFund("HERO", "게임·e스포츠", "커뮤니케이션 서비스", "Global X", "글로벌 주식"),
    ThemeFund("IBUY", "온라인 소매", "자유소비재", "Amplify", "글로벌 주식"),
    ThemeFund("IAI", "증권사·거래소", "금융", "iShares", "미국 주식"),
    ThemeFund("FINX", "핀테크", "금융", "Global X", "글로벌 주식", ("정보기술",)),
    ThemeFund("BOTZ", "로봇·자동화 및 AI", "산업재", "Global X", "글로벌 주식", ("정보기술",)),
    ThemeFund("IFRA", "미국 인프라", "산업재", "iShares", "미국 주식", ("유틸리티",)),
    ThemeFund("JETS", "항공사·항공산업", "산업재", "U.S. Global Investors", "글로벌 주식"),
    ThemeFund("COPX", "구리 광산", "소재", "Global X", "글로벌 주식"),
    ThemeFund("SLX", "철강", "소재", "VanEck", "글로벌 주식"),
    ThemeFund("GDX", "금광", "소재", "VanEck", "글로벌 주식"),
    ThemeFund("LIT", "리튬·배터리 밸류체인", "소재", "Global X", "글로벌 주식", ("자유소비재",)),
    ThemeFund("URA", "우라늄·원전 공급망", "에너지", "Global X", "글로벌 자산", ("유틸리티",)),
    ThemeFund("GRID", "스마트 전력망", "유틸리티", "First Trust", "글로벌 주식", ("산업재",)),
    ThemeFund("TAN", "태양광", "유틸리티", "Invesco", "글로벌 주식", ("에너지",)),
    ThemeFund("DTCR", "데이터센터·디지털 인프라", "부동산", "Global X", "글로벌 주식", ("정보기술", "커뮤니케이션 서비스")),
)

# Alternatives live inside the representative row and never enter the rankings.
ALTERNATIVES = {
    "IHAK": (ThemeFund("BUG", "사이버보안", "정보기술", "Global X", "글로벌 주식"),),
}

# Gaps are areas this dashboard has yet to map to a dedicated U.S.-listed ETF.
COVERAGE_GAPS = (
    ("정보기술", "반도체 장비"),
    ("필수소비재", "음료 전용"),
    ("부동산", "헬스케어 리츠 전용"),
)
