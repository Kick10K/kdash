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
    for i in range(entry + 1, last + 1):
        exit_day = sessions[i]
        signal = signals.get(exit_day)
        if signal is None:
            result["exitUnknown"] = True
            break
        if not signal:
            result.update(exit=exit_day, exitClose=round(daily[exit_day][3], 2),
                          exitReturn=percent(daily[exit_day][3], daily[day][3]))
            break
    return result


def phase_details(bands, weekly, dates, count, daily, sessions, signals, next_status):
    phases = []
    for start, end, months, change in bands:
        offset = len(dates) - count
        begin, finish = dates[offset + start], dates[offset + end]
        first, last = bisect_left(sessions, begin), bisect_right(sessions, finish) - 1
        phase_days = sessions[first:last + 1]
        daily_ok = bool(phase_days) and all(day in daily for day in phase_days)
        price_dates = phase_days if daily_ok else dates[offset + start:offset + end + 1]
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
            "range": [start, end], "start": begin, "end": finish, "months": months, "return": change,
            "priceBasis": "daily" if daily_ok else "weekly",
            "peak": {"date": best[0], "price": round(best[1], 2), "return": percent(best[1], entry_close)},
            "mdd": {"return": round(drawdown[0] * 100, 2), "from": drawdown[1], "to": drawdown[2]},
            "mmt": phase_mmt(daily, signals, sessions, first, last),
        }
        next_index = offset + end + 1
        if next_index < len(dates):
            next_day = dates[next_index]
            if next_status(weekly, dates[:next_index + 1]).get("status") in ("mixed", "down"):
                phase["weeklyExit"] = {"date": next_day, "return": percent(weekly[next_day][3], entry_close)}
        phases.append(phase)
    return phases
