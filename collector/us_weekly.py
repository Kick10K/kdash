"""Weekly U.S. ETF alignment using completed regular-session weeks."""

from __future__ import annotations

import datetime as dt
from itertools import combinations
import json
from math import isclose, prod
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import pandas_market_calendars as mcal
import requests

from us_mmt import (
    CACHE_DIR, FUNDS, NY, OUT_DIR as MMT_DIR, SPLITS, adjusted_bars, average,
    draw_chart, read_bars, update_bars,
)
from us_weekly_funds import ALTERNATIVES, COVERAGE_GAPS, THEMES
from us_weekly_phase import daily_signals, phase_details

OUT_DIR = MMT_DIR.with_name("us-weekly")
LOCAL_OUT_DIR = MMT_DIR.with_name("us-weekly-local")
HISTORY_DIR = CACHE_DIR.with_name("us-weekly-history")
ADDITIONAL_FUNDS = (
    ("SPY", "S&P 500", "시장", "benchmark"),
    ("IYZ", "통신 서비스", "커뮤니케이션 서비스", "industry"),
    ("PBJ", "식품·음료", "필수소비재", "industry"),
    ("KIE", "보험", "금융", "industry"),
    ("XPH", "제약", "헬스케어", "industry"),
    ("XHS", "헬스케어 서비스", "헬스케어", "industry"),
    ("REZ", "주거·헬스케어·셀프스토리지 리츠", "부동산", "industry"),
)
COMPARISON_FUNDS = tuple(fund for group in ALTERNATIVES.values() for fund in group)
THEME_BY_TICKER = {fund.ticker: fund for fund in (*THEMES, *COMPARISON_FUNDS)}
WEEKLY_FUNDS = (
    *ADDITIONAL_FUNDS[:1], *FUNDS, *ADDITIONAL_FUNDS[1:],
    *((fund.ticker, fund.name, fund.sector, "theme") for fund in THEMES),
)
LINES = ((4, "#136cbc"), (13, "#087c64"), (26, "#a55e00"), (52, "#7439a1"))
PERIODS = tuple(p for p, _ in LINES)
CHART_WEEKS = 216
LOOKBACK = 4
GAP_THRESHOLD = .5  # percentage points


def completed_weeks(start, now):
    today = now.astimezone(NY).date()
    start = start - dt.timedelta(days=start.weekday())
    schedule = mcal.get_calendar("NYSE").schedule(start, today + dt.timedelta(days=6))
    weeks = {}
    for _, sessions in schedule.groupby(schedule.index.to_period("W-FRI")):
        if sessions["market_close"].iloc[-1] <= now:
            weeks[sessions.index[-1].date().isoformat()] = tuple(sessions.index.strftime("%Y-%m-%d"))
    return weeks


def weekly_bars(bars, weeks):
    result = {}
    for date, sessions in weeks.items():
        if any(day not in bars for day in sessions):
            continue
        rows = [bars[day] for day in sessions]
        result[date] = (rows[0][0], max(r[1] for r in rows), min(r[2] for r in rows), rows[-1][3])
    return result


def pair_score(averages):
    return sum(a > b and not isclose(a, b, rel_tol=1e-12) for a, b in combinations(averages, 2))


def monday(day):
    date = dt.date.fromisoformat(day)
    return (date - dt.timedelta(days=date.weekday())).isoformat()


def add_archived_weeks(ticker, recent, weeks, as_of):
    path = HISTORY_DIR / f"{ticker}.json"
    if not path.exists() or not recent:
        return recent
    by_monday = {monday(day): (o, h, l, c) for day, o, h, l, c in json.loads(path.read_text())}
    old = {}
    for day, sessions in weeks.items():
        bar = by_monday.get(monday(day))
        if not bar or day > as_of:
            continue
        if any(sessions[0] < effective <= day for effective, _ in SPLITS.get(ticker, ())):
            continue
        ratio = prod(n for effective, n in SPLITS.get(ticker, ()) if day < effective <= as_of)
        old[day] = tuple(value / ratio for value in bar)
    overlap = [abs(old[day][3] / recent[day][3] - 1) for day in old.keys() & recent.keys()]
    if len(overlap) < 12 or median(overlap) > .005 or max(overlap) > .02:
        raise ValueError(f"{ticker} Alpaca·Market History 주간 종가 대조 실패")
    # Prefer the regular-session source. The archive can fill a verified past week,
    # while the reference week still requires the complete daily feed.
    return {**{day: bar for day, bar in old.items() if day < as_of}, **recent}


def metrics(rows, dates):
    length = max(PERIODS)
    if len(dates) < length or any(day not in rows for day in dates[-length:]):
        return {}
    need = length + LOOKBACK
    has_history = len(dates) >= need and all(day in rows for day in dates[-need:])
    closes = [rows[day][3] for day in dates[-(need if has_history else length):]]
    values = [average(closes, weeks, len(closes)) for weeks in PERIODS]
    score = pair_score(values)
    ties = any(isclose(a, b, rel_tol=1e-12) for a, b in combinations(values, 2))
    status = "up" if score == 6 else "down" if score == 0 and not ties else "mixed"
    trend = {}
    if has_history:
        prior = [average(closes, weeks, len(closes) - LOOKBACK) for weeks in PERIODS]
        delta = score - pair_score(prior)
        gap = 100 * (values[0] / values[-1] - prior[0] / prior[-1])
        direction = delta or (gap if abs(gap) >= GAP_THRESHOLD else 0)
        trend = {"direction": "improving" if direction > 0 else "weakening" if direction < 0 else "steady",
                 "scoreChange": delta, "gapChange": round(gap, 2)}
    return {"close": round(closes[-1], 2), "averages": [round(n, 2) for n in values],
            "status": status, "score": score, **trend}


def campaign_runs(averages):
    """Start at full alignment and keep the phase through the 4/26 exit close."""
    runs = []
    active = None
    previous_known = False
    above_13 = False
    for i, means in enumerate(averages):
        if any(mean is None for mean in means):
            if active is not None:
                active["exitReason"] = "gap"
                active = None
            previous_known = False
            continue
        short, thirteen, twenty_six, _ = means
        if active is None and pair_score(means) == 6:
            active = {"start": i, "end": i, "warnings": [], "lowerBound": not previous_known}
            above_13 = True
            runs.append(active)
        if active is not None:
            active["end"] = i
            if not isclose(short, thirteen, rel_tol=1e-12):
                if above_13 and short < thirteen:
                    active["warnings"].append(i)
                above_13 = short > thirteen
            if short < twenty_six and not isclose(short, twenty_six, rel_tol=1e-12):
                active["exitReason"] = "cross"
                active = None
        previous_known = True
    return runs


def chart_points(rows, dates, count):
    points = []
    averages = []
    first_visible = len(dates) - count
    for i, day in enumerate(dates):
        means = []
        for period in PERIODS:
            window = dates[max(0, i + 1 - period):i + 1]
            mean = sum(rows[d][3] for d in window) / period if (
                len(window) == period and all(d in rows for d in window)) else None
            means.append(mean)
        averages.append(means)
        if i >= first_visible:
            points.append([day, *rows.get(day, (None,) * 4),
                           *(round(mean, 4) if mean is not None else None for mean in means)])
    return points, [run for run in campaign_runs(averages) if run["end"] >= first_visible]


def read_history(ticker, session, today, cache_only):
    path = CACHE_DIR / f"{ticker}.ndjson"
    if not cache_only:
        try:
            return update_bars(session, ticker, path, today)
        except (OSError, ValueError, KeyError, requests.RequestException) as error:
            print(f"[미국 주봉] {ticker} 조회 실패: {error}")
    return read_bars(path.read_text(encoding="utf-8"), ticker) if path.exists() else {}


def build_weekly(existing=None, *, cache_only=False, now=None):
    now = now or dt.datetime.now(NY)
    histories = dict(existing or {})
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tickers = [ticker for ticker, *_ in WEEKLY_FUNDS]
    tickers.extend(fund.ticker for fund in COMPARISON_FUNDS)
    with requests.Session() as session:
        for ticker in tickers:
            if ticker not in histories:
                histories[ticker] = read_history(ticker, session, now.astimezone(NY).date(), cache_only)
    if not histories["SPY"]:
        raise RuntimeError("미국 주봉 기준 ETF SPY의 일봉 자료가 없습니다.")
    earliest = dt.date.fromisoformat(min(day for bars in histories.values() for day in bars))
    has_archive = HISTORY_DIR.exists() and any(HISTORY_DIR.glob("*.json"))
    start = min(earliest, now.astimezone(NY).date() - dt.timedelta(weeks=320)) if has_archive else earliest
    weeks = completed_weeks(start, now)
    benchmark = weekly_bars(histories["SPY"], weeks)
    if not benchmark:
        raise RuntimeError("수신을 마친 미국 주봉이 없습니다.")
    as_of = max(benchmark)
    daily = {ticker: adjusted_bars(ticker, bars, as_of) for ticker, bars in histories.items()}
    sessions = [day for week, days in weeks.items() if week <= as_of for day in days]
    signals = daily_signals(daily, sessions)
    publish_snapshot(daily, weeks, as_of, OUT_DIR, sessions, signals)
    if has_archive:
        publish_snapshot(daily, weeks, as_of, LOCAL_OUT_DIR, sessions, signals, local=True)
    if not cache_only:
        from us_etf_holdings import update_holdings

        update_holdings(tickers, now.astimezone(NY).date())


def publish_snapshot(daily, weeks, as_of, output, sessions, signals, *, local=False):
    dates = [day for day in weeks if day <= as_of]
    funds = []
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        alternatives = [
            (fund.ticker, fund.name, fund.sector, "theme")
            for fund in COMPARISON_FUNDS
        ]
        by_ticker = {}
        for ticker, name, sector, level in (*WEEKLY_FUNDS, *alternatives):
            adjusted = daily[ticker]
            rows = weekly_bars(adjusted, weeks)
            try:
                rows = add_archived_weeks(ticker, rows, weeks, as_of)
            except (OSError, ValueError, TypeError) as error:
                print(f"[미국 주봉] {ticker} 과거 이력 제외: {error}")
            fund = {"ticker": ticker, "name": name, "sector": sector, "level": level,
                    "lastWeek": max(rows, default=None)}
            if ticker in THEME_BY_TICKER:
                theme = THEME_BY_TICKER[ticker]
                fund.update(issuer=theme.issuer, exposure=theme.exposure, related=theme.related)
            # A sudden daily discontinuity is checked before mixing prices across a potential split.
            recent = [row[3] for row in list(adjusted.values())[-300:]]
            if all(.65 < b / a < 1.5 for a, b in zip(recent, recent[1:])):
                fund.update(metrics(rows, dates))
            if "status" in fund:
                first = dates.index(min(rows))
                fund["chartWeeks"] = min(CHART_WEEKS, len(dates)-first)
                chart_dates = dates[first:]
                points, runs = chart_points(rows, chart_dates, fund["chartWeeks"])
                phases = phase_details(runs, rows, chart_dates, fund["chartWeeks"], adjusted, sessions, signals[ticker])
                fund["alignmentPhases"] = phases
                if phases and phases[-1]["end"] == as_of and not phases[-1].get("exitReason"):
                    phase = phases[-1]
                    fund["age"] = {"start": phase["start"], "days": sum(day >= phase["start"] for day in sessions),
                                   "lowerBound": phase["lowerBound"]}
                bands = [phase["range"] for phase in phases]
                warnings = [mark["index"] for phase in phases for mark in phase["warnings"] if mark["index"] >= 0]
                fund["from"] = chart_dates[-fund["chartWeeks"]]
                fund["chart"] = f"{ticker}.png"
                draw_chart(stage / fund["chart"], rows, chart_dates, sessions=fund["chartWeeks"], lines=LINES,
                           alignment_bands=bands, alignment_warnings=warnings)
                fund["mobileChart"] = f"{ticker}-mobile.png"
                draw_chart(stage / fund["mobileChart"], rows, chart_dates, compact=True,
                           sessions=fund["chartWeeks"], lines=LINES, alignment_bands=bands,
                           alignment_warnings=warnings)
                if local:
                    fund["series"] = f"{ticker}-series.js"
                    previous_week_index = len(chart_dates) - fund["chartWeeks"] - 1
                    previous_week = rows.get(chart_dates[previous_week_index]) if previous_week_index >= 0 else None
                    payload = {"ticker": ticker, "date": as_of,
                               "previousClose": previous_week[3] if previous_week else None,
                               "points": points}
                    (stage / fund["series"]).write_text(
                        "window.KD_WEEKLY_SERIES=window.KD_WEEKLY_SERIES||{};"
                        f"window.KD_WEEKLY_SERIES[{json.dumps(ticker)}]="
                        + json.dumps(payload, separators=(",", ":")) + ";\n",
                        encoding="utf-8")
            by_ticker[ticker] = fund
        for ticker, *_ in WEEKLY_FUNDS:
            fund = by_ticker[ticker]
            if ticker in ALTERNATIVES:
                fund["alternatives"] = [by_ticker[item.ticker] for item in ALTERNATIVES[ticker]]
            funds.append(fund)
        available = sum("status" in row for row in funds)
        if not available:
            raise RuntimeError("주봉 배열을 계산할 수 있는 ETF가 없습니다.")
        payload = {"date": as_of, "lastCompletedWeek": max(weeks), "periods": PERIODS,
                   "lookback": LOOKBACK, "gapThreshold": GAP_THRESHOLD, "funds": funds,
                   "coverageGaps": COVERAGE_GAPS, "localHistory": local}
        snapshot = stage / "snapshot.js"
        snapshot.write_text("window.KD_US_WEEKLY=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) +
                            ";\n", encoding="utf-8")
        for image in stage.glob("*.png"):
            image.replace(output / image.name)
        for series in stage.glob("*-series.js"):
            series.replace(output / series.name)
        snapshot.replace(output / snapshot.name)
    print(f"[미국 주봉{' 로컬' if local else ''}] {as_of} ET · {available}/{len(funds)}개 판정")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="미국 업종 ETF 주봉 배열 갱신")
    parser.add_argument("--cache-only", action="store_true", help="저장된 일봉으로만 재계산")
    build_weekly(cache_only=parser.parse_args().cache_only)
