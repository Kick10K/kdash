"""Price and daily MMT events inside verified weekly alignment periods."""

from bisect import bisect_left, bisect_right

from us_mmt import FUNDS, SESSION_COUNT, measure, peer_percentile

PEERS = {ticker for ticker, *_ in FUNDS}


def daily_signals(histories, sessions):
    signals = {ticker: {} for ticker in histories}
    for index in range(SESSION_COUNT, len(sessions)):
        window = sessions[index - SESSION_COUNT:index + 1]
        peers = {ticker: measure(histories[ticker], window) for ticker in PEERS}
        if any(row is None for row in peers.values()):
            continue
        for ticker, bars in histories.items():
            data = peers[ticker] if ticker in peers else measure(bars, window)
            if data is None:
                continue
            returns = [row["return"] for symbol, row in peers.items() if symbol != ticker]
            signals[ticker][sessions[index]] = (all(passed for passed, _ in data["checks"])
                                               and peer_percentile(data["return"], returns) >= 70)
    return signals


def percent(value, base):
    return round(100 * (value / base - 1), 2)


def phase_mmt(daily, signals, sessions, first, last):
    coverage = [i for i in range(first, last + 1) if sessions[i] in signals]
    if not coverage:
        return {"state": "missing"}
    result = {"state": "not_met", "from": sessions[coverage[0]], "through": sessions[coverage[-1]],
              "complete": len(coverage) == last - first + 1}
    entry = next((i for i in coverage if signals[sessions[i]]), None)
    if entry is None:
        return result
    day = sessions[entry]
    prior = signals.get(sessions[entry - 1]) if entry else None
    result.update(state="met", entry=day, entryClose=round(daily[day][3], 2),
                  entryKind="entry" if prior is False else "already" if entry == first and prior else "observed")
    return result


def phase_details(runs, weekly, dates, count, daily, sessions, signals):
    phases = []
    offset = len(dates) - count
    for run in runs:
        start, end = run["start"], run["end"]
        begin, finish = dates[start], dates[end]
        first, last = bisect_left(sessions, begin), bisect_right(sessions, finish) - 1
        phase_days = sessions[first:last + 1]
        daily_ok = bool(phase_days) and all(day in daily for day in phase_days)
        price_dates = phase_days if daily_ok else dates[start:end + 1]
        bars = daily if daily_ok else weekly
        entry_close = weekly[begin][3]
        best = (begin, entry_close)
        peak_day, peak_close = begin, entry_close
        drawdown = (0, begin, begin)
        for day in price_dates[1:]:
            high, close = bars[day][1], bars[day][3]
            if high > best[1]:
                best = (day, high)
            if close > peak_close:
                peak_day, peak_close = day, close
            loss = close / peak_close - 1
            if loss < drawdown[0]:
                drawdown = (loss, peak_day, day)
        phase = {
            "range": [start - offset, end - offset], "start": begin, "end": finish,
            "months": round((end - start + 1) * 12 / 52, 1), "return": percent(weekly[finish][3], entry_close),
            "warnings": [{"index": i - offset, "date": dates[i]} for i in run["warnings"]],
            "lowerBound": run["lowerBound"],
            "priceBasis": "daily" if daily_ok else "weekly",
            "peak": {"date": best[0], "price": round(best[1], 2), "return": percent(best[1], entry_close)},
            "mdd": {"return": round(drawdown[0] * 100, 2), "from": drawdown[1], "to": drawdown[2]},
            "mmt": phase_mmt(daily, signals, sessions, first, last),
        }
        if reason := run.get("exitReason"):
            phase["exitReason"] = reason
        phases.append(phase)
    return phases
