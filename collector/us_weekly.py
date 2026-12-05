"""Weekly U.S. ETF alignment using completed regular-session weeks."""

from __future__ import annotations

import datetime as dt
from itertools import combinations
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas_market_calendars as mcal
import requests

from us_mmt import (
    CACHE_DIR, FUNDS, NY, OUT_DIR as MMT_DIR, adjusted_bars, average,
    draw_chart, read_bars, update_bars,
)

OUT_DIR = MMT_DIR.with_name("us-weekly")
ADDITIONAL_FUNDS = (
    ("SPY", "S&P 500", "시장", "benchmark"),
    ("IYZ", "통신 서비스", "커뮤니케이션 서비스", "industry"),
    ("PBJ", "식품·음료", "필수소비재", "industry"),
    ("KIE", "보험", "금융", "industry"),
    ("XPH", "제약", "헬스케어", "industry"),
    ("XHS", "헬스케어 서비스", "헬스케어", "industry"),
    ("REZ", "주거·헬스케어·셀프스토리지 리츠", "부동산", "industry"),
)
WEEKLY_FUNDS = (*ADDITIONAL_FUNDS[:1], *FUNDS, *ADDITIONAL_FUNDS[1:])
LINES = ((4, "#136cbc"), (13, "#087c64"), (26, "#a55e00"), (52, "#7439a1"))
PERIODS = tuple(p for p, _ in LINES)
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
    with requests.Session() as session:
        for ticker, *_ in WEEKLY_FUNDS:
            if ticker not in histories:
                histories[ticker] = read_history(ticker, session, now.astimezone(NY).date(), cache_only)
    if not histories["SPY"]:
        raise RuntimeError("미국 주봉 기준 ETF SPY의 일봉 자료가 없습니다.")
    earliest = min(day for bars in histories.values() for day in bars)
    weeks = completed_weeks(dt.date.fromisoformat(earliest), now)
    benchmark = weekly_bars(histories["SPY"], weeks)
    if not benchmark:
        raise RuntimeError("수신을 마친 미국 주봉이 없습니다.")
    as_of = max(benchmark)
    dates = [day for day in weeks if day <= as_of]
    funds = []
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUT_DIR) as tmp:
        stage = Path(tmp)
        for ticker, name, sector, level in WEEKLY_FUNDS:
            adjusted = adjusted_bars(ticker, histories[ticker], as_of)
            rows = weekly_bars(adjusted, weeks)
            fund = {"ticker": ticker, "name": name, "sector": sector, "level": level,
                    "lastWeek": max(rows, default=None)}
            # A sudden daily discontinuity is checked before mixing prices across a potential split.
            recent = [row[3] for row in list(adjusted.values())[-300:]]
            if all(.65 < b / a < 1.5 for a, b in zip(recent, recent[1:])):
                fund.update(metrics(rows, dates))
            if "status" in fund:
                fund["chart"] = f"{ticker}.png"
                draw_chart(stage / fund["chart"], rows, dates, sessions=52, lines=LINES)
                fund["mobileChart"] = f"{ticker}-mobile.png"
                draw_chart(stage / fund["mobileChart"], rows, dates, compact=True, sessions=52, lines=LINES)
                fund["from"] = dates[-52]
            funds.append(fund)
        available = sum("status" in row for row in funds)
        if not available:
            raise RuntimeError("주봉 배열을 계산할 수 있는 ETF가 없습니다.")
        payload = {"date": as_of, "lastCompletedWeek": max(weeks), "periods": PERIODS,
                   "lookback": LOOKBACK, "gapThreshold": GAP_THRESHOLD, "funds": funds}
        snapshot = stage / "snapshot.js"
        snapshot.write_text("window.KD_US_WEEKLY=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) +
                            ";\n", encoding="utf-8")
        for image in stage.glob("*.png"):
            image.replace(OUT_DIR / image.name)
        snapshot.replace(OUT_DIR / snapshot.name)
    print(f"[미국 주봉] {as_of} ET · {available}/{len(funds)}개 판정")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="미국 업종 ETF 주봉 배열 갱신")
    parser.add_argument("--cache-only", action="store_true", help="저장된 일봉으로만 재계산")
    build_weekly(cache_only=parser.parse_args().cache_only)
