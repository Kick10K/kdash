"""Cross-check published sector flows and rankings against stored KRX rows."""

from collections import defaultdict
from math import isclose

import config as C
from sector_rotation import INVESTOR_GROUPS, WINDOWS


def summarize_raw_day(day, primary):
    summaries, stocks_by_market = {}, {"KS": {}, "KQ": {}}
    for ticker, stock in day["stocks"].items():
        if stock["m"] not in stocks_by_market or stock["cap"] <= 0:
            continue
        if any(word in stock["n"] for word in C.EXCLUDE_NAME_WORDS):
            continue
        stocks_by_market[stock["m"]][ticker] = stock

    for market, stocks in stocks_by_market.items():
        market_cap = sum(stock["cap"] for stock in stocks.values())
        coverage = {key for ticker in stocks for key in day["flows"].get(ticker, {})}
        required = {key for group in INVESTOR_GROUPS.values() for key in group}
        if not market_cap or required - coverage:
            raise ValueError(f"{day['date']} {market} 종목 또는 투자자 수급 누락: {sorted(required - coverage)}")
        caps = defaultdict(float)
        totals = {group: defaultdict(float) for group in INVESTOR_GROUPS}
        for ticker, stock in stocks.items():
            sector = primary.get(ticker, "미분류 종목")
            caps[sector] += stock["cap"]
            raw = day["flows"].get(ticker, {})
            for group, investors in INVESTOR_GROUPS.items():
                totals[group][sector] += sum(raw.get(inv, 0) for inv in investors)
        for group, net in totals.items():
            rate = sum(net.values()) / market_cap
            summaries[group, market] = {sec: (net[sec], cap * rate) for sec, cap in caps.items()}
    return summaries, stocks_by_market


def check_sector_flows(day, period, audit_days, audit_stocks, primary, data):
    date = day["date"]
    if date != data["date"] or date != period[-1]:
        raise ValueError(f"{date} 수급 기준일 불일치")
    for market, stocks in audit_stocks.items():
        rows = data["rotation_stocks"][market]
        if len(rows) != len(stocks) or {row[0] for row in rows} != stocks.keys():
            raise ValueError(f"{date} {market} 종목 목록 불일치")
        for ticker, name, sector, cap, *net in rows:
            stock = stocks[ticker]
            flows = day["flows"].get(ticker, {})
            expected = [round(sum(flows.get(inv, 0) for inv in group), 3)
                        for group in INVESTOR_GROUPS.values()]
            if net != expected or (name, sector, cap) != (
                    stock["n"], primary.get(ticker, "미분류 종목"), stock["cap"]):
                raise ValueError(f"{date} {market} {ticker} 종목별 수급 또는 섹터 불일치")

    windows = data["sector_rotation_windows"]
    if set(windows) != {str(n) for n in WINDOWS if n <= len(period)}:
        raise ValueError(f"{date} 수급 기간 누락")
    for size, window in windows.items():
        dates = period[-int(size):]
        if window["from"] != dates[0]:
            raise ValueError(f"{date} {size}거래일 수급 시작일 불일치")
        for (group, market) in audit_days[date]:
            totals = defaultdict(lambda: [0.0, 0.0])
            for d in dates:
                for sector, (net, baseline) in audit_days[d][group, market].items():
                    totals[sector][0] += net
                    totals[sector][1] += baseline
            rows = window["investors"].get(group, {}).get(market, [])
            if len(rows) != len(totals) or {r["sector"] for r in rows} != totals.keys():
                raise ValueError(f"{date} {size}거래일 {market} {group} 섹터 목록 불일치")
            for row in rows:
                net, baseline = totals[row["sector"]]
                values = (net, baseline, net - baseline)
                if any(not isclose(row[key], value, rel_tol=0, abs_tol=.00051)
                       for key, value in zip(("actual", "expected", "excess"), values)):
                    raise ValueError(f"{date} {size}거래일 {market} {group} {row['sector']} 수급 불일치")

    for side, sign in (("buy", 1), ("sell", -1)):
        for investor in C.INVESTORS:
            cap_by_ticker = {t: s["cap"] for market in audit_stocks.values() for t, s in market.items()}
            eligible = {t: sign * day["flows"].get(t, {}).get(investor, 0) for t in cap_by_ticker}
            strength = {t: amount / cap_by_ticker[t] for t, amount in eligible.items() if amount >= C.MIN_AMOUNT}
            rows = data["lists"][side][investor]
            ordered = sorted(strength.values(), reverse=True)[:C.TOP_N]
            if (len({r["t"] for r in rows}) != len(ordered) or
                    [strength.get(r["t"]) for r in rows] != ordered):
                raise ValueError(f"{date} {investor} {side} 상위 {C.TOP_N} 순위 불일치")
            for row in rows:
                t = row["t"]
                if row["amt"] != round(eligible[t]) or row["sec"] != primary.get(t):
                    raise ValueError(f"{date} {investor} {side} {t} 순매매대금 또는 섹터 불일치")
