"""Share of eligible stocks closing above their 20-session moving average."""
from collections import deque
import gzip
import json
import math
import tempfile

import config as C

WINDOW = 20
MARKETS = ("KS", "KQ")
EXCLUDED_NAMES = (*C.EXCLUDE_NAME_WORDS, "기업인수목적")
PREFIX = "window.KD_MARKET_BREADTH="


def market_breadth(days):
    previous = {}
    breadth = {}
    for day in days:
        current = {}
        counts = {market: [0, 0] for market in MARKETS}
        for ticker, stock in day["stocks"].items():
            market, close = stock["m"], stock["c"]
            if market not in counts or close is None or not math.isfinite(close) or close <= 0:
                continue
            if any(word in stock["n"] for word in EXCLUDED_NAMES):
                continue
            prices = previous.get(ticker)
            if prices is None:
                prices = deque(maxlen=WINDOW)
            prices.append(close)
            current[ticker] = prices
            if len(prices) == WINDOW:
                counts[market][1] += 1
                counts[market][0] += close * WINDOW > math.fsum(prices)
        previous = current
        if any(total for _, total in counts.values()):
            breadth[day["date"]] = counts
    return breadth


def sector_breadth_counts(sectors):
    # The stored percentage is rounded to a whole number and there are at most 12 representative stocks.
    return {row["sector"]: [round(row["breadth"] * row["n"] / 100), row["n"]]
            for row in sectors if row["n"] and row["breadth"] is not None}


def update_market_breadth(updated_sectors=None):
    paths = sorted(C.RAW_DIR.glob("????-??-??.json.gz"))

    def read_days():
        for path in paths:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                yield json.load(handle)

    rows = market_breadth(read_days())
    output = C.OUT_DIR / "market-breadth.js"
    sector_days = {}
    if output.exists():
        saved = json.loads(output.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip(";\n"))
        sector_days = saved.get("sectorDays", {})
    if updated_sectors:
        sector_days.update(updated_sectors)
    payload = json.dumps({"window": WINDOW, "days": rows, "sectorDays": dict(sorted(sector_days.items()))},
                         ensure_ascii=False, separators=(",", ":"))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(f"{PREFIX}{payload};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 브레스] {len(rows)}거래일 저장")
