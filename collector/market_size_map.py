"""Daily turnover and price comparisons for KRX market-size indices."""
from datetime import date, timedelta
import json
import tempfile

import config as C

INDICES = {
    "1002": "코스피 대형", "1003": "코스피 중형", "1004": "코스피 소형",
    "2002": "코스닥 대형", "2003": "코스닥 중형", "2004": "코스닥 소형",
}
PERIODS = (5, 20)
PREFIX = "window.KD_MARKET_SIZE_MAP="


def _measure(series, dates, end, size):
    start = end - size + 1
    previous_start = start - size
    if previous_start < 0:
        return None
    points = []
    for code, name in INDICES.items():
        pairs = [series[code].get(day) for day in dates[previous_start:end + 1]]
        if any(pair is None for pair in pairs):
            return None
        old = sum(value for _, value in pairs[:size]) / size
        new = sum(value for _, value in pairs[size:]) / size
        if old <= 0:
            return None
        points.append({"code": code, "name": name, "old": old, "new": new,
                       "x": round((new / old - 1) * 100, 2),
                       "y": round((pairs[-1][0] / pairs[size - 1][0] - 1) * 100, 2)})
    return {"start": dates[start], "previousStart": dates[previous_start],
            "previousEnd": dates[start - 1], "points": points}


def _weekly(series, dates, end):
    """Compare nine calendar weeks against the 20 sessions before the first week."""
    groups = {}
    for day in dates[:end + 1]:
        week = date.fromisoformat(day).isocalendar()[:2]
        groups.setdefault(week, []).append(day)
    weeks = list(groups.values())[-9:]
    if len(weeks) < 9:
        return None
    first = dates.index(weeks[0][0])
    if first < 20:
        return None
    base = dates[first - 20:first]
    if any(day not in series[code] for code in INDICES for day in dates[first - 20:end + 1]):
        return None

    def average(code, days):
        return sum(series[code][day][1] for day in days) / len(days)

    return {
        "baseStart": base[0], "baseEnd": base[-1],
        "base": {code: average(code, base) for code in INDICES},
        "weeks": [
            {"start": days[0], "end": days[-1], "count": len(days),
             "amounts": {code: average(code, days) for code in INDICES}}
            for days in weeks
        ],
    }


def update_market_size_map(dates: list[str]) -> None:
    if not dates:
        return
    from kiwoom import index_code, price_series

    output = C.OUT_DIR / "market-size-map.js"
    saved = {}
    if output.exists():
        saved = json.loads(output.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip(";\n"))
    missing = {day for day in dates if any(str(size) not in saved.get(day, {}) for size in PERIODS)}
    targets = sorted(missing | {dates[-1]})
    weekly_missing = [day for day in dates if "weekly" not in saved.get(day, {})]
    start = (date.fromisoformat(min(targets + weekly_missing)) - timedelta(days=150)).strftime("%Y%m%d")
    end = targets[-1].replace("-", "")
    series = {}
    for code in INDICES:
        history = price_series(index_code(code, INDICES[code]), start, end)
        series[code] = {
            date.fromisoformat(day).isoformat(): (close, value)
            for day, (close, value) in history.items() if value > 0
        }
    calendar = sorted(set(targets).union(*(points.keys() for points in series.values())))
    positions = {day: i for i, day in enumerate(calendar)}
    for day in targets:
        windows = {str(size): point for size in PERIODS
                   if (point := _measure(series, calendar, positions[day], size)) is not None}
        if windows:
            for size, window in windows.items():
                prior = _measure(series, calendar, positions[day] - int(size), int(size))
                if prior:
                    window["prior"] = prior
            saved[day] = {**saved.get(day, {}), **windows}

    for day in weekly_missing:
        if day in saved and day in positions:
            weekly = _weekly(series, calendar, positions[day])
            if weekly:
                saved[day]["weekly"] = weekly

    if not saved:
        raise ValueError("규모별 지수의 비교 기간 자료 부족")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(PREFIX + json.dumps(saved, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 규모별 거래대금·등락] {len(saved)}거래일 저장 · 최근 {max(saved)}")
    if not all(key in saved.get(targets[-1], {}) for key in ("5", "20", "weekly")):
        raise RuntimeError(f"{targets[-1]} 규모별 지수의 비교 기간 자료 부족")
