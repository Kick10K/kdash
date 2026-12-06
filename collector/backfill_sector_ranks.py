"""Reconstruct the Korean rank history from KRX prices and point-in-time market caps."""

from concurrent.futures import ThreadPoolExecutor
import argparse
import datetime as dt
import gzip
import json
from pathlib import Path
from time import sleep

from dateutil.relativedelta import relativedelta

import config as C

MARKETS = {"KOSPI": "KS", "KOSDAQ": "KQ"}


def save_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()))
    temporary.replace(path)


def fetch_prices(day, tickers):
    from pykrx.website.krx.market.core import 전종목시세

    frame = 전종목시세().fetch(day.replace("-", ""), "ALL")
    if frame.empty or any((frame["MKT_NM"] == market).sum() < 500 for market in MARKETS):
        raise ValueError(f"{day} 코스피·코스닥 시세 범위 부족")
    selected = frame[frame["MKT_NM"].isin(MARKETS) & frame["ISU_SRT_CD"].isin(tickers)]
    fields = ["ISU_SRT_CD", "MKT_NM", "TDD_CLSPRC", "FLUC_RT", "MKTCAP"]
    result = {}
    for ticker, market, close, change, cap in selected[fields].itertuples(index=False, name=None):
        if close in ("-", "") or cap in ("-", ""):
            continue
        close = float(close.replace(",", ""))
        cap = float(cap.replace(",", ""))
        if close > 0 and cap > 0:
            result[ticker] = [MARKETS[market], close, float(change.replace(",", "")) if change not in ("-", "") else 0,
                              round(cap / 1e8, 1)]
    if len(result) < len(tickers) * .5:
        raise ValueError(f"{day} 분류 종목 시세 범위 부족")
    return result


def collect(start, finish, tickers, cache):
    from pykrx import stock

    warmup = start - dt.timedelta(days=55)
    want_from, want_to = (day.strftime("%Y%m%d") for day in (warmup, finish))
    indices = {}
    for name, code in (("KOSPI", "1001"), ("KOSDAQ", "2001")):
        series = stock.get_index_ohlcv(want_from, want_to, code)["종가"]
        indices[name] = dict(zip(series.index.strftime("%Y-%m-%d"), map(float, series)))
        sleep(.6)
    dates = sorted(indices["KOSPI"])
    if not dates or dates != sorted(indices["KOSDAQ"]) or dates[-1] != finish.isoformat():
        raise ValueError("코스피·코스닥 거래일 이력이 일치하지 않습니다.")
    save_json(cache / "indices.json.gz", indices)
    pending = [day for day in dates if not (C.RAW_DIR / f"{day}.json.gz").exists()
               and not (cache / f"{day}.json.gz").exists()]

    def save_day(day):
        for attempt in range(3):
            try:
                save_json(cache / f"{day}.json.gz", fetch_prices(day, tickers))
                return
            except Exception as error:
                if attempt == 2:
                    raise RuntimeError(f"{day} KRX 종목 시세 조회 실패") from error
                sleep(6 * (attempt + 1))

    with ThreadPoolExecutor(max_workers=2) as pool:
        batch_size = 12
        for offset in range(0, len(pending), batch_size):
            futures = []
            for day in pending[offset:offset + batch_size]:
                futures.append(pool.submit(save_day, day))
                sleep(.65)
            for future in futures:
                future.result()
            if (offset // batch_size) % 4 == 0:
                print(f"[과거 섹터 시세] {min(offset + batch_size, len(pending))}/{len(pending)} 미수집 거래일", flush=True)


def import_marcap(start, end, tickers, cache, folder):
    """Fill missing KRX price sessions from the FinanceData marcap archive."""
    import FinanceDataReader as fdr
    import pandas as pd

    warmup = start - dt.timedelta(days=55)
    indices = {}
    for name, code in (("KOSPI", "KS11"), ("KOSDAQ", "KQ11")):
        series = fdr.DataReader(code, warmup, end)["Close"].round(2)
        reference = fdr.DataReader(f"NAVER:{name}", warmup, end)["Close"].round(2)
        if not series.equals(reference):
            raise ValueError(f"{name} 지수 이력이 독립 조회와 일치하지 않습니다.")
        indices[name] = dict(zip(series.index.strftime("%Y-%m-%d"), map(float, series)))
    dates = sorted(indices["KOSPI"])
    if not dates or dates != sorted(indices["KOSDAQ"]) or dates[-1] != end.isoformat():
        raise ValueError("코스피·코스닥 거래일 이력이 일치하지 않습니다.")

    pending = {day for day in dates if not (C.RAW_DIR / f"{day}.json.gz").exists()
               and not (cache / f"{day}.json.gz").exists()}
    years = sorted({int(day[:4]) for day in pending})
    columns = ["Date", "Code", "Market", "Close", "ChangesRatio", "Marcap"]
    for year in years:
        frame = pd.read_parquet(folder / f"marcap-{year}.parquet", columns=columns)
        frame = frame[frame["Market"].isin(MARKETS) & frame["Code"].isin(tickers)]
        if frame.duplicated(["Date", "Code"]).any():
            raise ValueError(f"{year} 종목별 시세가 중복됐습니다.")
        for date, group in frame.groupby("Date"):
            day = date.date().isoformat()
            path = cache / f"{day}.json.gz"
            if day not in pending and not path.exists():
                continue
            result = {
                ticker: [MARKETS[market], float(close), round(float(change), 2), round(float(cap) / 1e8, 1)]
                for ticker, market, close, change, cap in group[columns[1:]].dropna().itertuples(index=False, name=None)
                if close > 0 and cap > 0
            }
            if day in pending:
                if len(result) < len(tickers) * .5:
                    raise ValueError(f"{day} 보관 시세 범위 부족")
                save_json(path, result)
                pending.remove(day)
            else:
                direct = read_json(path)
                common = direct.keys() & result.keys()
                if len(common) < len(direct) * .95 or any(
                    direct[ticker] != result[ticker] for ticker in common
                ):
                    raise ValueError(f"{day} 보관 시세와 직접 수집 시세 불일치")
    if pending:
        raise ValueError(f"유효한 거래일 중 {len(pending)}일의 종목 시세 누락: {min(pending)}부터")
    save_json(cache / "indices.json.gz", indices)


def read_json(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def publish(start, end, members, cache):
    from analyze import Panel, monthly_sector_returns, previous_month_ends, sector_rank_rows, sector_revision
    from sector_rank_history import (PREFIX, compact_ranks, major_sector_members, rank_snapshot,
                                     with_monthly, write_history_file)

    indices = read_json(cache / "indices.json.gz")
    tickers = set().union(*members.values())
    days = []
    for day in sorted(indices["KOSPI"]):
        if day > end.isoformat():
            break
        path = C.RAW_DIR / f"{day}.json.gz"
        if path.exists():
            stocks = {ticker: row for ticker, row in read_json(path)["stocks"].items() if ticker in tickers}
        else:
            stocks = {
                ticker: {"m": market, "c": close, "r": round(change, 2), "cap": cap, "n": ticker}
                for ticker, (market, close, change, cap) in read_json(cache / f"{day}.json.gz").items()
                if ticker in tickers
            }
        days.append({"date": day, "stocks": stocks, "flows": {},
                     "index": {name: {"c": series[day]} for name, series in indices.items()}})
    panel = Panel(days)
    revision = sector_revision()
    major_members = major_sector_members(members, C.ROOT / "docs" / "sector-groups.js")
    live_file = C.OUT_DIR / "sector-ranks.js"
    archive_file = C.OUT_DIR / "sector-ranks-archive.js"
    archive_prefix = "window.KD_SECTOR_RANK_ARCHIVE="
    current = json.loads(live_file.read_text().removeprefix(PREFIX).removesuffix(";"))
    saved = (json.loads(archive_file.read_text().removeprefix(archive_prefix).removesuffix(";"))
             if archive_file.exists() else {})
    history = {}
    month_ends = previous_month_ends(panel.dates)
    for i, data in enumerate(days):
        day = data["date"]
        if day < start.isoformat():
            continue
        if i < 20:
            raise ValueError(f"{day} 이전 KRX 가격 이력 부족")
        panel.cap_last = panel.cap.loc[day].dropna()
        panel.market = {ticker: row["m"] for ticker, row in data["stocks"].items()}
        old = saved.get(day)
        live = current.get(day)
        reference = live if live and live[0] >= 20 else old
        if reference and reference[1] == revision and len(reference) >= 4:
            packed_major = reference[3]
            major = None
        else:
            major, _ = sector_rank_rows(panel, day, major_members, lookback=40)
            packed_major = compact_ranks(major)
        base = month_ends.get(day)
        returns = monthly_sector_returns(panel, day, base, members, major_members)
        if day in current:
            current[day] = with_monthly([*current[day][:3], packed_major], base, returns)
            if current[day][0] >= 20:
                continue
        if old and old[1] == revision:
            history[day] = with_monthly([*old[:3], packed_major], base, returns)
        else:
            sectors, _ = sector_rank_rows(panel, day, members, lookback=40)
            history[day] = rank_snapshot({"sectors": sectors, "sectors_major": major,
                                          "sector_classification_revision": revision,
                                          "sector_monthly_base": base, "sector_monthly_returns": returns}, 20)
        if (i + 1) % 50 == 0:
            print(f"[과거 섹터 순위] {i+1}/{len(days)}거래일 · {day}", flush=True)
    write_history_file(archive_file, archive_prefix, history)
    write_history_file(live_file, PREFIX, current)
    if history:
        print(f"[과거 섹터 순위] {min(history)}~{max(history)} · {len(history)}거래일", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--marcap-dir", type=Path, help="FinanceData parquet files (requires pyarrow)")
    parser.add_argument("--collect-only", action="store_true")
    args = parser.parse_args()
    from analyze import load_sector_map

    cache = C.ROOT / "work" / "kr-sector-rank-prices"
    cache.mkdir(parents=True, exist_ok=True)
    _, members, _ = load_sector_map({})
    tickers = set().union(*members.values())
    start = args.end - relativedelta(years=3)
    if args.marcap_dir:
        import_marcap(start, args.end, tickers, cache, args.marcap_dir)
    elif not args.cache_only:
        collect(start, args.end, tickers, cache)
    if not args.collect_only:
        publish(start, args.end, members, cache)


if __name__ == "__main__":
    main()
