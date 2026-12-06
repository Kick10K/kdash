"""Publish daily KRX stock turnover grouped by the dashboard's primary sector."""

import gzip
import json
from math import isfinite

import config as C


def aggregate_day(stocks, primary, parents):
    groups = [{}, {}]
    total = 0.0
    markets = set()
    for ticker, stock in stocks.items():
        market = stock.get("m")
        turnover = stock.get("tv")
        if market not in {"KS", "KQ"} or not isinstance(turnover, (int, float)) or not isfinite(turnover) or turnover < 0:
            continue
        if turnover > 0:
            markets.add(market)
        total += turnover
        sector = primary.get(ticker)
        if not sector:
            continue
        for rows, name in zip(groups, (sector, parents.get(sector, "기타 업종"))):
            entry = rows.setdefault(name, [0.0, 0])
            entry[0] += turnover
            entry[1] += 1
    if markets != {"KS", "KQ"}:
        return None
    return [round(total, 1), *[
        {name: [round(value, 1), count] for name, (value, count) in group.items()}
        for group in groups
    ]]


def update_sector_turnover():
    from analyze import load_sector_map, raw_dates, sector_revision

    primary, _, _ = load_sector_map({})
    groups_file = C.ROOT / "docs" / "sector-groups.js"
    source = groups_file.read_text(encoding="utf-8")
    groups = json.loads(source.split("=", 1)[1].strip().removesuffix(";"))
    parents = {child: parent for parent, children in groups.items() for child in children}

    days = {}
    for day in raw_dates():
        with gzip.open(C.RAW_DIR / f"{day}.json.gz", "rt", encoding="utf-8") as file:
            snapshot = json.load(file)
        days[day] = aggregate_day(snapshot["stocks"], primary, parents)

    if not any(days.values()):
        raise ValueError("코스피·코스닥 거래대금 자료가 없습니다.")
    payload = json.dumps({"revision": sector_revision(), "days": days}, ensure_ascii=False, separators=(",", ":"))
    C.OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = C.OUT_DIR / "sector-turnover.js"
    temporary = target.with_suffix(".tmp")
    temporary.write_text("window.KD_SECTOR_TURNOVER=" + payload + ";\n", encoding="utf-8")
    temporary.replace(target)
    print(f"[섹터 거래대금] {sum(row is not None for row in days.values())}거래일 저장")


if __name__ == "__main__":
    update_sector_turnover()
