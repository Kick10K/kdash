"""섹터별 시장 공통 수급 차감 (백만원)."""

from __future__ import annotations

from collections import defaultdict

import config as C


WINDOWS = (1, 5, 20)
INVESTOR_GROUPS = {
    "foreign": ("외국인",),
    "institution": ("기관",),
    "retail": ("개인",),
    "three": C.INVESTORS,
}


def rotation_universe(day: dict) -> dict:
    markets = {"KS": [], "KQ": []}
    for ticker, stock in day["stocks"].items():
        market = stock["m"]
        if market not in markets or not stock["cap"] or stock["cap"] <= 0:
            continue
        if any(word in stock["n"] for word in C.EXCLUDE_NAME_WORDS):
            continue
        markets[market].append((ticker, stock["cap"]))
    return markets


def rotation_stock_snapshot(day: dict, primary: dict) -> dict:
    stocks, flows = day["stocks"], day["flows"]
    return {
        market: [
            [ticker, stocks[ticker]["n"], primary.get(ticker) or "미분류 종목", cap,
             *[round(sum(flows.get(ticker, {}).get(inv, 0.0) for inv in group), 3)
               for group in INVESTOR_GROUPS.values()]]
            for ticker, cap in rows
        ]
        for market, rows in rotation_universe(day).items()
    }


def sector_rotation(day: dict, primary: dict) -> dict:
    """시장별·투자자별로 순매수액에서 시총 비례 기대액을 차감한다."""
    flows = day["flows"]
    result = {key: {} for key in INVESTOR_GROUPS}
    for market, stocks in rotation_universe(day).items():
        # 시장 전체에 특정 주체의 기록이 없다면 수집 누락과 전 종목 0원을 구분할 수 없다.
        investors_seen = {key for ticker, _ in stocks for key in flows.get(ticker, {})}
        total_cap = sum(cap for _, cap in stocks)
        for key, investors in INVESTOR_GROUPS.items():
            if not set(investors) <= investors_seen:
                continue
            net = {ticker: sum(flows.get(ticker, {}).get(inv, 0.0) for inv in investors)
                   for ticker, _ in stocks}
            total_flow = sum(net.values())
            amounts = defaultdict(lambda: [0.0, 0.0])
            for ticker, cap in stocks:
                sector = primary.get(ticker) or "미분류 종목"
                amounts[sector][0] += net[ticker]
                amounts[sector][1] += total_flow * cap / total_cap
            result[key][market] = amounts
    return result


def rotation_windows(dates: list, daily: dict) -> dict:
    result = {}
    for window in WINDOWS:
        if len(dates) < window:
            continue
        period = dates[-window:]
        groups = {}
        for key in INVESTOR_GROUPS:
            markets = {}
            for market in ("KS", "KQ"):
                if any(market not in daily[date][key] for date in period):
                    continue
                amounts = defaultdict(lambda: [0.0, 0.0])
                for date in period:
                    for sector, (actual, expected) in daily[date][key][market].items():
                        amounts[sector][0] += actual
                        amounts[sector][1] += expected
                markets[market] = [
                    {"sector": sector, "actual": round(actual, 3), "expected": round(expected, 3),
                     "excess": round(actual - expected, 3)}
                    for sector, (actual, expected) in sorted(amounts.items())
                ]
            groups[key] = markets
        result[str(window)] = {"from": period[0], "investors": groups}
    return result
