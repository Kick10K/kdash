"""키움 통합 순매수 원본과 KDASH 일별 자료를 생성한다."""
import argparse
import datetime as dt
import fcntl
import gzip
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import config as C
from kiwoom import amounts, client, FLOW_REQUEST, number, ticker

KST = dt.timezone(dt.timedelta(hours=9))
FLOW_DIR = C.RAW_DIR / "kiwoom"
LABELS = {"ind_invsr": "개인", "frgnr_invsr": "외국인", "orgn": "기관",
          "invtrt": "투신", "penfnd_etc": "연기금", "samo_fund": "사모"}


def validate(rows):
    if len(rows) < 1000 or not any(any(row.values()) for row in rows.values()):
        raise ValueError("수급 1,000종목 미만 또는 전체 금액 0원")


def collect_flow(api, day):
    rows = {}
    for row in api.pages("ka10066", "mrkcond", FLOW_REQUEST, "opaf_invsr_trde"):
        code = ticker(row)
        if code in rows:
            raise ValueError(f"ka10066 중복 {code}")
        rows[code] = amounts(row)
    validate(rows)
    top = sorted(rows, key=lambda code: (-abs(rows[code]["frgnr_invsr"] + rows[code]["orgn"]), code))[:20]
    differences = []
    for code in top:
        expected = amounts(api.investor(code, day))
        fields = [key for key in expected if expected[key] != rows[code][key]]
        if fields:
            differences.append((code, fields))
    if differences:
        raise ValueError(f"ka10066 대조 불일치 {len(differences)}/20종목 {differences}. ka10059 전 종목 수집 전환 검토")
    print(f"{day} ka10066 / ka10059 상위 20종목 12항목 일치")
    return rows, top


def indices(api, day):
    result = {}
    for code, name in (("001", "KOSPI"), ("101", "KOSDAQ")):
        series = api.index(code, day)
        current, previous = next(series), next(series)
        if current["dt"] != day or previous["dt"] >= day:
            raise ValueError(f"{name} 기준일 오류")
        close = abs(number(current["cur_prc"])) / 100
        prior = abs(number(previous["cur_prc"])) / 100
        value = number(current["trde_prica"])
        if min(close, prior, value) <= 0:
            raise ValueError(f"{name} 지수 오류")
        result[name] = {"c": float(close), "r": round(float((close / prior - 1) * 100), 2),
                        "tv": float(value / 100)}
    return result


def quotes(api, universe, day):
    stocks = {}
    for row in api.quotes(sorted(universe)):
        code = ticker(row)
        if row["dt"] != day:
            raise ValueError(f"{code} 시세 기준일 불일치")
        if code in stocks or code not in universe:
            raise ValueError(f"시세 중복 또는 미등록 종목 {code}")
        market, info = universe[code]
        close = abs(number(row["cur_prc"]))
        cap = number(row["mac"])
        if cap <= 0 or close <= 0:
            raise ValueError(f"{code} 종가 또는 시총 누락")
        stocks[code] = {"n": info["name"], "m": market, "c": float(close),
                        "o": float(abs(number(row["open_pric"]))) or None,
                        "r": float(number(row["flu_rt"])), "cap": float(cap),
                        "tv": float(number(row["trde_prica"])), "volume": int(number(row["trde_qty"]))}
    if stocks.keys() != universe.keys():
        raise ValueError("종목 목록과 시세 범위 불일치")
    return stocks


def write(path, payload, replace=False):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if path.suffix == ".gz":
        data = gzip.compress(data, mtime=0)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    temp = Path(tmp.name)
    try:
        if replace:
            temp.replace(path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def publish(day, rows, checked, stocks, index, tr):
    validate(rows)
    if len(stocks) < 1000:
        raise ValueError("시세 1,000종목 미만")
    for market in ("KS", "KQ"):
        codes = {code for code, stock in stocks.items() if stock["m"] == market}
        if not codes or not any(any(rows[code].values()) for code in codes & rows.keys()):
            raise ValueError(f"{market} 수급 누락")
        if not any(stocks[code]["tv"] > 0 for code in codes):
            raise ValueError(f"{market} 거래대금 누락")
        if not codes.issubset(rows):
            raise ValueError(f"{market} 종목별 수급 누락")
    date = dt.datetime.strptime(day, "%Y%m%d").date().isoformat()
    file = FLOW_DIR / f"flow_{day}.json"
    raw = C.RAW_DIR / f"{date}.json.gz"
    if file.exists() or raw.exists():
        raise FileExistsError(f"{day} 기존 파일 보존")
    flow = {"date": day, "source": tr, "exchange": "KRX+NXT", "unit": "KRW",
            "verified_by_ka10059": checked, "stocks": rows}
    # 원본은 원, 기존 KDASH 계산 입력은 백만원이다.
    normalized = {code: {name: values[field] / 1_000_000 for field, name in LABELS.items()}
                  for code, values in rows.items() if code in stocks}
    snapshot = {"v": 2, "date": date, "source": "kiwoom", "stocks": stocks,
                "flows": normalized, "index": index, "fx": None}
    from sector_audit import summarize_raw_day
    summarize_raw_day(snapshot, {})
    write(file, flow)
    try:
        write(raw, snapshot)
    except OSError:
        file.unlink()
        raise
    files = sorted(FLOW_DIR.glob("flow_????????.json"))
    write(FLOW_DIR / "latest.json", json.loads(files[-1].read_text()), replace=True)
    write(FLOW_DIR / "manifest.json", {"latest": files[-1].name, "files": [f.name for f in files]}, replace=True)
    print(f"{date} {tr} {len(rows)}종목 저장")


def backfill(api, day):
    from stock_prices import cache_prices
    date = dt.datetime.strptime(day, "%Y%m%d").date().isoformat()
    path = C.ROOT / "work" / "stock-prices" / f"{date}.json"
    if not path.exists():
        from stock_prices import latest_available
        if date > latest_available(dt.datetime.now(KST)):
            raise ValueError(f"{date} 과거 시세 공개 전")
        cache_prices(date)
    cached = json.loads(path.read_text())
    if cached["date"] != date:
        raise ValueError("과거 시세 기준일 오류")
    stocks = cached["stocks"]
    rows = {}
    for code, stock in stocks.items():
        row = api.investor(code, day)
        rows[code] = amounts(row)
        if number(row["cur_prc"]) == 0:
            raise ValueError(f"{code} 종가 누락")
        stock.update(c=float(abs(number(row["cur_prc"]))), r=float(number(row["flu_rt"])),
                     tv=float(number(row["acc_trde_prica"])), volume=int(number(row["acc_trde_qty"])))
    return rows, stocks


def collect(date):
    from exchange_calendars import get_calendar
    now = dt.datetime.now(KST)
    day = date.strftime("%Y%m%d")
    if not get_calendar("XKRX").is_session(date.isoformat()):
        print(f"{day} 휴장")
        return False
    if date > now.date() or (date == now.date() and now.time() < dt.time(20, 10)):
        raise ValueError("한국시간 20:10 이후에 수집하세요.")
    FLOW_DIR.mkdir(parents=True, exist_ok=True)
    with (FLOW_DIR / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (C.RAW_DIR / f"{date}.json.gz").exists():
            return True
        if (FLOW_DIR / f"flow_{day}.json").exists():
            raise FileExistsError(f"{day} 수급 원본이 이미 있습니다.")
        api = client()
        index = indices(api, day)
        if date == now.date():
            rows, checked = collect_flow(api, day)
            stocks = quotes(api, api.universe(), day)
            if dt.datetime.now(KST).date() != date:
                raise ValueError("수집 도중 거래일이 변경됐습니다.")
            publish(day, rows, checked, stocks, index, "ka10066")
        else:
            rows, stocks = backfill(api, day)
            publish(day, rows, [], stocks, index, "ka10059")
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=dt.date.fromisoformat, default=dt.datetime.now(KST).date())
    try:
        collect(parser.parse_args().date)
    except (ValueError, OSError, KeyError, StopIteration) as error:
        raise SystemExit(str(error)) from None
