"""키움 통합 순매수대금(원)과 기존 KRX 매수·매도 이력을 보관한다."""
from __future__ import annotations

import gzip
import json
import tempfile

import config as C
MARKETS = (("KOSPI", "KS"), ("KOSDAQ", "KQ"))

PREFIX = "window.KD_MARKET_FLOWS="


def _fetch_flows(targets: list[str]) -> dict:
    updates = {}
    for date in targets:
        with gzip.open(C.RAW_DIR / f"{date}.json.gz", "rt") as handle:
            day = json.load(handle)
        if day.get("source") != "kiwoom":
            continue
        updates[date] = {}
        for _, market in MARKETS:
            codes = [code for code, stock in day["stocks"].items() if stock["m"] == market]
            updates[date][market] = {
                investor + "Net": round(sum(day["flows"].get(code, {}).get(key, 0) for code in codes) * 1e6)
                for investor, key in (("foreign", "외국인"), ("institution", "기관"))
            }
    return updates


def _index_closes(date: str) -> dict:
    source = C.RAW_DIR / f"{date}.json.gz"
    if not source.exists():
        return {}
    with gzip.open(source, "rt", encoding="utf-8") as handle:
        indices = json.load(handle).get("index", {})
    return {code: indices.get(market, {}).get("c") for market, code in MARKETS}


def update_market_flow_trends(dates: list[str], refresh: list[str]) -> None:
    if not dates:
        return

    output = C.OUT_DIR / "market-flow-trends.js"
    saved = {}
    if output.exists():
        try:
            previous = json.loads(output.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip(";\n"))
            saved = {date: previous[date] for date in dates if date in previous}
        except (ValueError, TypeError):
            pass
    targets = sorted(set(refresh).union(set(dates) - saved.keys()))
    if targets:
        saved.update(_fetch_flows(targets))
    targets = [day for day in targets if day in saved]
    index_dates = set(targets).union(
        date for date, rows in saved.items()
        if any("indexClose" not in rows.get(code, {}) for _, code in MARKETS)
    )
    if not index_dates:
        return
    for date in index_dates:
        closes = _index_closes(date)
        for _, code in MARKETS:
            saved[date][code]["indexClose"] = closes.get(code)

    payload = ",\n".join(f'{json.dumps(date)}:{json.dumps(rows, separators=(",", ":"))}'
                          for date, rows in sorted(saved.items()))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(PREFIX + "{\n" + payload + "\n};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 투자자 수급] {len(saved)}거래일 저장 (최근 {max(saved)})")
