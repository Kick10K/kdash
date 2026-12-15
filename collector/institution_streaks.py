"""Publish consecutive buying or selling days for the displayed institution rankings."""

import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from exchange_calendars import get_calendar

import config as C


def write_institution_streaks():
    published = {path.stem: path for path in C.OUT_DIR.glob("????-??-??.js")}
    raw = sorted(C.RAW_DIR.glob("????-??-??.json.gz"))
    if not published or not raw:
        return

    sessions = get_calendar("XKRX").sessions_in_range(raw[0].name[:10], raw[-1].name[:10])
    dates = sessions.strftime("%Y-%m-%d")
    previous_session = dict(zip(dates[1:], dates))
    previous = {investor: {} for investor in C.INVESTORS}
    previous_markets = {investor: set() for investor in C.INVESTORS}
    last_day = None
    snapshots = {}

    latest = max(published)
    for path in raw:
        day = path.name[:10]
        if day > latest:
            break
        with gzip.open(path, "rt", encoding="utf-8") as file:
            source = json.load(file)
        stocks, amounts = source["stocks"], source["flows"]
        adjacent = last_day is not None and previous_session.get(day) == last_day
        for investor in C.INVESTORS:
            runs = {}
            markets = set()
            for ticker, values in amounts.items():
                amount = values.get(investor, 0)
                stock = stocks.get(ticker)
                if not amount or not stock:
                    continue
                market = stock["m"]
                markets.add(market)
                direction = 1 if amount > 0 else -1
                prior = previous[investor].get(ticker) if adjacent else None
                if prior and prior[0] == direction:
                    runs[ticker] = (direction, prior[1] + 1, prior[2])
                else:
                    runs[ticker] = (direction, 1, not adjacent or market not in previous_markets[investor])
            previous[investor] = runs
            previous_markets[investor] = markets
        last_day = day

        if day not in published:
            continue
        lists = json.loads(published[day].read_text(encoding="utf-8").split("=", 2)[2].rstrip(";"))["lists"]
        snapshot = {}
        for investor, runs in previous.items():
            counts = {}
            for side, direction in (("buy", 1), ("sell", -1)):
                for row in lists[side][investor]:
                    ticker = row["t"]
                    run = runs.get(ticker)
                    if run and run[0] == direction:
                        _, count, lower_bound = run
                        counts[ticker] = f"{count}+" if lower_bound else count
            snapshot[investor] = counts
        snapshots[day] = snapshot

    output = C.OUT_DIR / "institution-streaks.js"
    payload = "window.KD_INSTITUTION_STREAKS=" + json.dumps(
        snapshots, ensure_ascii=False, separators=(",", ":")
    ) + ";\n"
    if output.exists() and output.read_text(encoding="utf-8") == payload:
        return
    with NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, delete=False) as file:
        file.write(payload)
        temporary = Path(file.name)
    temporary.chmod(0o644)
    temporary.replace(output)


if __name__ == "__main__":
    write_institution_streaks()
