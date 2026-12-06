"""Build the US sector rotation views from representative ETF daily bars."""

import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas_market_calendars as mcal

from us_mmt import adjusted_bars, NY


def month_key(day):
    return int(day[:4]) * 12 + int(day[5:7])


def price_return(bars, start, end):
    if start not in bars or end not in bars:
        return None
    return (bars[end][3] / bars[start][3] - 1) * 100


def rounded(value):
    return round(value, 5) if value is not None else None


def rotation_payloads(histories, funds, now):
    benchmark = histories["SPY"]
    schedule = mcal.get_calendar("NYSE").schedule(min(benchmark), now.astimezone(NY).date())
    sessions = list(schedule[schedule["market_close"] <= now].index.strftime("%Y-%m-%d"))
    as_of = next(day for day in reversed(sessions) if day in benchmark)
    sessions = [day for day in sessions if day <= as_of]
    month_ends = {month_key(day): day for day in sessions}
    funds = [fund for fund in funds if fund[3] != "benchmark"]
    adjusted = {ticker: adjusted_bars(ticker, histories[ticker], as_of)
                for ticker in ["SPY", *(fund[0] for fund in funds)]}
    first = max(0, len(sessions) - 830)
    history = {}
    for index in range(first, len(sessions)):
        day = sessions[index]
        month = month_key(day)
        base5 = sessions[index - 5] if index >= 5 else None
        base20 = sessions[index - 20] if index >= 20 else None
        bases = [base5, base20, *(month_ends.get(month - offset) for offset in (1, 2, 3))]
        spy5, spy20 = [price_return(adjusted["SPY"], base, day) for base in bases[:2]]
        groups = {"major": [], "middle": []}
        for ticker, name, _, level in funds:
            r5, r20, m1, m2, m3 = [price_return(adjusted[ticker], base, day) for base in bases]
            if all(value is None for value in (r5, r20, m1, m2, m3)):
                continue
            ex5 = r5 - spy5 if r5 is not None and spy5 is not None else None
            ex20 = r20 - spy20 if r20 is not None and spy20 is not None else None
            group = "major" if level == "sector" else "middle"
            groups[group].append([name, None, "SPY", rounded(r5), rounded(ex5), rounded(r20), rounded(ex20),
                                  rounded(m1), rounded(m3), None, rounded(m2), ticker])
        history[day] = [index, "us-etf-v1", groups["middle"], groups["major"], bases[2],
                        dict(zip(("5", "20", "m1", "m2", "m3"), bases))]

    turnover = {}
    for day in sessions[-80:]:
        middle, major = {}, {}
        for ticker, name, _, level in funds:
            bar = histories[ticker].get(day)
            amount = bar[4] if bar and len(bar) > 4 else None
            group = major if level == "sector" else middle
            group[f"{name} · {ticker}"] = [round(amount) if amount is not None else None, None]
        turnover[day] = [None, middle, major]
    return history, {"days": turnover}


def publish_rotation(histories, funds, now, output):
    history, turnover = rotation_payloads(histories, funds, now)
    files = (
        ("sector-ranks-series.js", "KD_SECTOR_RANKS", history),
        ("sector-turnover-series.js", "KD_SECTOR_TURNOVER", turnover),
    )
    with TemporaryDirectory(dir=output) as temp:
        for filename, name, payload in files:
            path = Path(temp) / filename
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            path.write_text(f"window.{name}={data};\n", encoding="utf-8")
        for filename, _, _ in files:
            (Path(temp) / filename).replace(output / filename)
    print(f"[미국 섹터 순위·거래대금] {max(history)} ET · {len(history)}거래일")
