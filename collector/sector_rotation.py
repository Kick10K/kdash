"""섹터별 시장 공통 수급 차감."""

from __future__ import annotations

from collections import defaultdict

import config as C


def sector_rotation(day: dict, primary: dict) -> list[dict] | None:
    """3기관 합산 순매수에서 시장별 시총 비례 기대액을 차감한다 (백만원)."""
    markets = {"KS": [], "KQ": []}
    for ticker, stock in day["stocks"].items():
        market = stock["m"]
        if market not in markets or not stock["cap"] or stock["cap"] <= 0:
            continue
        if any(word in stock["n"] for word in C.EXCLUDE_NAME_WORDS):
            continue
        markets[market].append((ticker, stock["cap"]))

    flows = day["flows"]
    amounts = defaultdict(lambda: [0.0, 0.0])
    for stocks in markets.values():
        # 원천 파일은 순매수 0원과 수급 응답 누락을 모두 생략한다.
        # 시장 전체에서 한 주체가 비어 있으면 해당 일의 이동을 표시하지 않는다.
        investors_seen = {key for ticker, _ in stocks for key in flows.get(ticker, {})}
        if not set(C.INVESTORS) <= investors_seen:
            return None
        total_cap = sum(cap for _, cap in stocks)
        total_flow = sum(flows.get(ticker, {}).get(key, 0.0) for ticker, _ in stocks for key in C.INVESTORS)
        for ticker, cap in stocks:
            sector = primary.get(ticker) or "미분류 종목"
            amounts[sector][0] += sum(flows.get(ticker, {}).get(key, 0.0) for key in C.INVESTORS)
            amounts[sector][1] += total_flow * cap / total_cap

    return [
        {"sector": sector, "actual": round(actual, 3), "expected": round(expected, 3),
         "excess": round(actual - expected, 3)}
        for sector, (actual, expected) in sorted(amounts.items())
    ]
