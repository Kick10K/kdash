"""KRX 주식시장 투자자별 일별 매수·매도대금(원)."""
from __future__ import annotations

import json
import tempfile

import config as C
from fetch_krx import MARKETS

PREFIX = "window.KD_MARKET_FLOWS="
INVESTORS = {"foreign": "외국인합계", "institution": "기관합계"}


def update_market_flow_trends(dates: list[str], refresh: list[str]) -> None:
    from pykrx import stock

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
    if not targets:
        return
    start, end = (date.replace("-", "") for date in (targets[0], targets[-1]))
    updates = {date: {} for date in targets}
    for market, code in MARKETS:
        series = []
        for side in ("매수", "매도"):
            frame = stock.get_market_trading_value_by_date(start, end, market, on=side)
            if frame.empty or not set(INVESTORS.values()).issubset(frame.columns):
                raise ValueError(f"{market} {side}대금 응답 없음")
            frame.index = frame.index.strftime("%Y-%m-%d")
            values = frame.reindex(targets)[list(INVESTORS.values())]
            if values.isna().any().any() or (values < 0).any().any():
                raise ValueError(f"{market} {side}대금 일부 누락 또는 부호 오류")
            series.append(values)
        for date in targets:
            updates[date][code] = {
                investor: [int(values.at[date, column]) for values in series]
                for investor, column in INVESTORS.items()
            }
    saved.update(updates)
    payload = ",\n".join(f'{json.dumps(date)}:{json.dumps(rows, separators=(",", ":"))}'
                          for date, rows in sorted(saved.items()))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(PREFIX + "{\n" + payload + "\n};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[시장 투자자 수급] {len(saved)}거래일 저장 (최근 {max(saved)})")
