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


def update_market_breadth():
    paths = sorted(C.RAW_DIR.glob("????-??-??.json.gz"))

    def read_days():
        for path in paths:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                yield json.load(handle)

    rows = market_breadth(read_days())
    payload = json.dumps({"window": WINDOW, "days": rows}, separators=(",", ":"))
    output = C.OUT_DIR / "market-breadth.js"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(f"window.KD_MARKET_BREADTH={payload};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 브레스] {len(rows)}거래일 저장")
