"""섹터별 시장 공통 수급 차감 (백만원)."""

from __future__ import annotations

from collections import defaultdict

import config as C


WINDOWS = (1, 5, 20)


def sector_rotation(day: dict, primary: dict) -> dict:
    """시장별로 3기관 순매수액에서 시총 비례 기대액을 차감한다."""
    markets = {"KS": [], "KQ": []}
    for ticker, stock in day["stocks"].items():
        market = stock["m"]
        if market not in markets or not stock["cap"] or stock["cap"] <= 0:
            continue
        if any(word in stock["n"] for word in C.EXCLUDE_NAME_WORDS):
            continue
        markets[market].append((ticker, stock["cap"]))

    flows = day["flows"]
    result = {}
    for market, stocks in markets.items():
        # 시장 전체에 특정 주체의 기록이 없다면 수집 누락과 전 종목 0원을 구분할 수 없다.
        investors_seen = {key for ticker, _ in stocks for key in flows.get(ticker, {})}
        if not set(C.INVESTORS) <= investors_seen:
            result[market] = None
            continue
        total_cap = sum(cap for _, cap in stocks)
        net = {ticker: sum(flows.get(ticker, {}).get(key, 0.0) for key in C.INVESTORS)
               for ticker, _ in stocks}
        total_flow = sum(net.values())
        amounts = defaultdict(lambda: [0.0, 0.0])
        for ticker, cap in stocks:
            sector = primary.get(ticker) or "미분류 종목"
            amounts[sector][0] += net[ticker]
            amounts[sector][1] += total_flow * cap / total_cap
        result[market] = amounts
    return result


def rotation_windows(dates: list, daily: dict) -> dict:
    result = {}
    for window in WINDOWS:
        if len(dates) < window:
            continue
        period = dates[-window:]
        markets = {}
        for market in ("KS", "KQ"):
            if any(daily[date][market] is None for date in period):
                continue
            amounts = defaultdict(lambda: [0.0, 0.0])
            for date in period:
                for sector, (actual, expected) in daily[date][market].items():
                    amounts[sector][0] += actual
                    amounts[sector][1] += expected
            markets[market] = [
                {"sector": sector, "actual": round(actual, 3), "expected": round(expected, 3),
                 "excess": round(actual - expected, 3)}
                for sector, (actual, expected) in sorted(amounts.items())
            ]
        result[str(window)] = {"from": period[0], "markets": markets}
    return result
