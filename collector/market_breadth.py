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


def historical_days(first_live_day):
    """Use point-in-time names for SPAC filtering and check the stored price archive."""
    import pandas as pd

    market_codes = {"KOSPI": "KS", "KOSDAQ": "KQ", "KOSDAQ GLOBAL": "KQ"}
    root = C.ROOT / "work" / "krics"
    for year in range(2021, int(first_live_day[:4]) + 1):
        frame = pd.read_parquet(root / "marcap" / f"marcap-{year}.parquet",
                                columns=["Date", "Code", "Name", "Market", "Close", "Marcap"])
        frame = frame[frame["Market"].isin(market_codes) & (frame["Close"] > 0) & (frame["Marcap"] > 0)]
        for session, group in frame.groupby("Date"):
            date = session.date().isoformat()
            if date >= first_live_day:
                return
            with gzip.open(root / "full-prices" / f"{date}.json.gz", "rt", encoding="utf-8") as handle:
                prices = json.load(handle)
            stocks = {code: {"m": market_codes[market], "c": close, "n": name}
                      for _, code, name, market, close, _ in group.itertuples(index=False, name=None)}
            if len(stocks) != len(group) or len(stocks) != len(prices) or any(
                    prices[code][:2] != [row["m"], row["c"]] for code, row in stocks.items()):
                raise ValueError(f"{date} 과거 시세 대조 실패")
            yield {"date": date, "stocks": stocks}


def update_market_breadth(updated_sectors=None, *, backfill=False):
    paths = sorted(C.RAW_DIR.glob("????-??-??.json.gz"))

    def read_days():
        if backfill:
            yield from historical_days(paths[0].name[:10])
        for path in paths:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                yield json.load(handle)

    rows = market_breadth(read_days())
    output = C.OUT_DIR / "market-breadth.js"
    sector_days = {}
    if output.exists():
        saved = json.loads(output.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip(";\n"))
        sector_days = saved.get("sectorDays", {})
        if backfill and any(rows.get(day) != value for day, value in saved["days"].items()):
            raise ValueError("기존 시장 브레스와 과거 자료 계산 결과가 다릅니다.")
        rows = {**saved["days"], **rows}
    if updated_sectors:
        sector_days.update(updated_sectors)
    payload = json.dumps({"window": WINDOW, "days": dict(sorted(rows.items())), "sectorDays": dict(sorted(sector_days.items()))},
                         ensure_ascii=False, separators=(",", ":"))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(f"{PREFIX}{payload};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 브레스] {len(rows)}거래일 저장")
