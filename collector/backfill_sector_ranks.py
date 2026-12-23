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

    warmup = start - relativedelta(months=7)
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

    warmup = start - relativedelta(months=7)
    indices = {}
    for name, code, krx_code in (("KOSPI", "KS11", "1001"), ("KOSDAQ", "KQ11", "2001")):
        series = fdr.DataReader(code, warmup, end)["Close"].round(2)
        reference = fdr.DataReader(f"NAVER:{name}", warmup, end)["Close"].round(2)
        if len(reference) < len(series):
            from pykrx import stock

            direct = stock.get_index_ohlcv(warmup.strftime("%Y%m%d"), end.strftime("%Y%m%d"), krx_code)["종가"].round(2)
            reference = reference.combine_first(direct)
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
    index_path = cache / "indices.json.gz"
    saved = read_json(index_path) if index_path.exists() else {}
    save_json(index_path, {name: {**saved.get(name, {}), **series}
                           for name, series in indices.items()})


def read_json(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def publish(start, end, members, cache, *, extended=False):
    from analyze import Panel, raw_dates, sector_revision
    from sector_rank_history import PREFIX, major_sector_members, industry_sector_members, write_history_file
    from sector_weighted_ranks import WeightedSectorRanks
    from sector_rank_members import RankMemberInputs, write_rank_members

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
    industry_members = industry_sector_members(members, C.INDUSTRY_TAXONOMY)
    live_file = C.OUT_DIR / "sector-ranks.js"
    archive_file = C.OUT_DIR / ("sector-ranks-extended.js" if extended else "sector-ranks-archive.js")
    archive_prefix = "window.KD_SECTOR_RANK_EXTENDED=" if extended else "window.KD_SECTOR_RANK_ARCHIVE="
    current = json.loads(live_file.read_text().removeprefix(PREFIX).removesuffix(";"))
    history = (json.loads(archive_file.read_text().removeprefix(archive_prefix).removesuffix(";"))
               if archive_file.exists() else {})
    ranks = WeightedSectorRanks(panel, members, major_members, industry_members)
    # A backfill that ends before the latest snapshot still shares its catalog
    # with the live view, so use current stock names where they are available.
    latest_raw = max(raw_dates(), default="")
    names = dict(panel.name)
    if latest_raw > end.isoformat():
        snapshot = read_json(C.RAW_DIR / f"{latest_raw}.json.gz")
        names.update({ticker: stock["n"] for ticker, stock in snapshot["stocks"].items() if ticker in tickers})
    rank_members = RankMemberInputs(ranks, names, members, major_members, industry_members)
    required_dates = set()
    published_dates = {path.stem for path in C.OUT_DIR.glob("????-??-??.js")}
    for i, data in enumerate(days):
        day = data["date"]
        if day < start.isoformat():
            continue
        if i < 20:
            raise ValueError(f"{day} 이전 KRX 가격 이력 부족")
        market = {ticker: row["m"] for ticker, row in data["stocks"].items()}
        live = day in published_dates
        prior_sessions = current[day][0] if live and day in current else 20
        snapshot = ranks.snapshot(day, market, revision, prior_sessions)
        required_dates.update([day, *snapshot[5].values()])
        if live:
            current[day] = snapshot
            if prior_sessions >= 20:
                history.pop(day, None)
                continue
        history[day] = [20, *snapshot[1:]]
        if (i + 1) % 50 == 0:
            print(f"[과거 섹터 순위] {i+1}/{len(days)}거래일 · {day}", flush=True)
    write_rank_members(C.OUT_DIR, revision, rank_members.catalog, rank_members.rows(required_dates))
    write_history_file(archive_file, archive_prefix, history)
    write_history_file(live_file, PREFIX, current)
    if history:
        print(f"[과거 섹터 순위] {min(history)}~{max(history)} · {len(history)}거래일", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=dt.date.fromisoformat, help="순위를 복원할 첫 거래일")
    parser.add_argument("--end", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--cache-dir", type=Path, default=C.ROOT / "work" / "krics" / "full-prices")
    parser.add_argument("--marcap-dir", type=Path, help="FinanceData parquet files (requires pyarrow)")
    parser.add_argument("--collect-only", action="store_true")
    parser.add_argument("--extended-archive", action="store_true", help="별도 과거 순위 파일을 갱신")
    args = parser.parse_args()
    from analyze import load_sector_map

    cache = args.cache_dir
    cache.mkdir(parents=True, exist_ok=True)
    _, members, _ = load_sector_map({})
    tickers = set().union(*members.values())
    start = args.start or args.end - relativedelta(years=3)
    if start > args.end:
        parser.error("--start는 --end보다 늦을 수 없습니다.")
    if args.marcap_dir:
        import_marcap(start, args.end, tickers, cache, args.marcap_dir)
    elif not args.cache_only:
        collect(start, args.end, tickers, cache)
    if not args.collect_only:
        indices = read_json(cache / "indices.json.gz")
        missing = [day for day in indices["KOSPI"] if day <= args.end.isoformat() and not (C.RAW_DIR / f"{day}.json.gz").exists() and not (cache / f"{day}.json.gz").exists()]
        if missing:
            raise ValueError(f"전체 종목 가격 캐시 미수집 {len(missing)}거래일 ({min(missing)}부터)")
        publish(start, args.end, members, cache, extended=args.extended_archive)


if __name__ == "__main__":
    main()
