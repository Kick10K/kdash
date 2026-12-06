"""Build the U.S. ETF MMT page's derived signals and chart images."""
from __future__ import annotations

import datetime as dt
import json
import math
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import requests

import config as C

# (sector ETF ticker, sector name, industry ETFs from the issuer's GICS map)
SECTORS = (
    ("XLK", "정보기술", (("XSD", "반도체"), ("XSW", "소프트웨어·서비스"))),
    ("XLC", "커뮤니케이션 서비스", ()),
    ("XLY", "자유소비재", (("XHB", "주택 건설"), ("XRT", "소매"))),
    ("XLP", "필수소비재", ()),
    ("XLE", "에너지", (("XOP", "석유·가스 탐사·생산"), ("XES", "석유·가스 장비·서비스"))),
    ("XLF", "금융", (("KBE", "은행"), ("KRE", "지역은행"))),
    ("XLV", "헬스케어", (("XBI", "바이오"), ("XHE", "의료기기"))),
    ("XLI", "산업재", (("XAR", "항공우주·방산"), ("XTN", "운송"))),
    ("XLB", "소재", (("XME", "금속·광업"),)),
    ("XLRE", "부동산", ()),
    ("XLU", "유틸리티", ()),
)
FUNDS = [(ticker, name, name, "sector") for ticker, name, _ in SECTORS] + [
    (ticker, name, sector, "industry")
    for _, sector, funds in SECTORS for ticker, name in funds
]
RULES = (
    "종가가 150일선과 200일선 위",
    "150일선이 200일선 위",
    "200일선이 20거래일 전보다 높음",
    "50일선이 150일선과 200일선 위",
    "종가가 50일선 위",
    "52주 저점 대비 30% 이상",
    "52주 고점 대비 하락폭 25% 이내",
    "ETF 상대강도 70 이상",
)
# State Street's 2025-11-20 share split notice. Ratios are new shares / old shares.
SPLITS = {ticker: (("2025-12-05", 2),) for ticker in ("XLK", "XLY", "XLE", "XLU", "XLB")}
# State Street's 2020 reverse splits for the two oil and gas ETFs.
SPLITS.update({"XES": (("2020-03-30", 0.1),), "XOP": (("2020-03-30", 0.25),)})
SESSION_COUNT = 252
DAILY_HISTORY_WEEKS = 380
NY = ZoneInfo("America/New_York")
CACHE_DIR = C.ROOT / "work" / "us-mmt"
OUT_DIR = C.OUT_DIR / "us-mmt"
BASE = "https://getmarkethistory.com/api/v1/bars/stocks/us"


def read_bars(text: str, ticker: str) -> dict:
    bars = {}
    for line in text.splitlines():
        obj = json.loads(line)
        if obj["symbol"] != ticker:
            raise ValueError("종목코드 불일치")
        if obj.get("is_gap"):
            continue
        day = obj["timestamp"][:10]  # exchange sessions start at midnight New York, still same date in UTC
        opened, high, low, close = (float(obj[col]) for col in ("open", "high", "low", "close"))
        if not (0 < low <= min(opened, close) <= max(opened, close) <= high < math.inf):
            raise ValueError(f"{ticker} {day} 일봉 가격 오류")
        bars[day] = (opened, high, low, close)
    return bars


def update_bars(session: requests.Session, ticker: str, path: Path, today: dt.date) -> dict:
    cached = read_bars(path.read_text(), ticker) if path.exists() else {}
    # The undated sample has 100 sessions and can refresh an existing history.
    # Keyless dated history has its own one-per-30-second limit.
    cache_is_current = len(cached) >= 451 and max(cached) >= (today - dt.timedelta(days=120)).isoformat()
    params = {} if cache_is_current else {
        "start": (today - dt.timedelta(days=729)).isoformat(), "end": today.isoformat(), "limit": 1000,
    }
    for attempt in range(3):
        try:
            response = session.get(f"{BASE}/{ticker}/1d", params=params, timeout=25)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
            continue
        if attempt < 2 and response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            time.sleep(max(31, int(retry_after) if retry_after.isdigit() else 31))
            continue
        if attempt < 2 and 500 <= response.status_code < 600:
            time.sleep(attempt + 1)
            continue
        response.raise_for_status()
        break
    incoming = read_bars(response.text, ticker)
    if not incoming:
        raise ValueError("일봉 응답 없음")
    if params and len(incoming) < 451:
        raise ValueError(f"과거 이력 부족 ({len(incoming)}거래일)")
    cached.update(incoming)
    # Keep raw bars in the local cache only. The public snapshot contains scores and chart images.
    cutoff = (today - dt.timedelta(weeks=DAILY_HISTORY_WEEKS)).isoformat()
    cached = {day: bar for day, bar in sorted(cached.items()) if day >= cutoff}
    temp = path.with_suffix(".tmp")
    temp.write_text("\n".join(
        json.dumps(dict(symbol=ticker, timestamp=day, **dict(zip(("open", "high", "low", "close"), row))))
        for day, row in cached.items()
    ), encoding="utf-8")
    temp.replace(path)
    if params:
        time.sleep(31)
    return cached


def adjusted_bars(ticker: str, bars: dict, date: str) -> dict:
    result = {}
    for day, bar in sorted(bars.items()):
        if day > date:
            break
        divisor = math.prod(ratio for effective, ratio in SPLITS.get(ticker, ()) if day < effective <= date)
        result[day] = tuple(value / divisor for value in bar)
    return result


def average(values, count, end):
    return sum(values[end-count:end]) / count


def measure(bars: dict, dates: list[str]):
    if len(dates) < SESSION_COUNT + 1 or any(day not in bars for day in dates[-(SESSION_COUNT + 1):]):
        return None
    # A sharp discontinuity can indicate an unrecorded split. Wait for a confirmed split ratio.
    rows = [bars[day] for day in dates[-(SESSION_COUNT + 1):]]
    closes = [row[3] for row in rows]
    if any(not 0.65 < cur / prev < 1.5 for prev, cur in zip(closes, closes[1:])):
        return None
    end = len(closes)
    close, low, high = closes[-1], min(row[2] for row in rows[-SESSION_COUNT:]), max(row[1] for row in rows[-SESSION_COUNT:])
    ma50, ma150, ma200 = (average(closes, period, end) for period in (50, 150, 200))
    prior_ma200 = average(closes, 200, end - 20)
    low_gain, high_drop = (close / low - 1) * 100, (1 - close / high) * 100
    return {
        "return": (close / closes[0] - 1) * 100,
        "checks": [
            (close > max(ma150, ma200), f"종가 ${close:,.2f} / 비교값 ${max(ma150, ma200):,.2f}"),
            (ma150 > ma200, f"150일 ${ma150:,.2f} / 200일 ${ma200:,.2f}"),
            (ma200 > prior_ma200, f"${prior_ma200:,.2f} → ${ma200:,.2f}"),
            (ma50 > max(ma150, ma200), f"50일 ${ma50:,.2f} / 비교값 ${max(ma150, ma200):,.2f}"),
            (close > ma50, f"종가 ${close:,.2f} / 50일 ${ma50:,.2f}"),
            (low_gain >= 30, f"{low_gain:+.2f}% · 저점 ${low:,.2f}"),
            (high_drop <= 25, f"{high_drop:.2f}% · 고점 ${high:,.2f}"),
        ],
    }


def peer_percentile(value, peers):
    return sum(1 if peer < value else .5 if peer == value else 0 for peer in peers) * 100 / len(peers)


def draw_alignment_labels(ax, bands, compact):
    from matplotlib.font_manager import FontProperties, findfont

    font = FontProperties(size=6 if compact else 7)
    korean = False
    for family in ("Apple SD Gothic Neo", "Noto Sans CJK KR", "NanumGothic", "Malgun Gothic"):
        try:
            font.set_file(findfont(family, fallback_to_default=False))
            korean = True
            break
        except ValueError:
            continue
    renderer = ax.figure.canvas.get_renderer()
    spacing = ax.transData.transform((1, 0))[0] - ax.transData.transform((0, 0))[0]
    lane_ends = [-math.inf, -math.inf]
    lower, upper = ax.get_xlim()
    for start, end, months, _ in bands:
        label = f"{months:.1f}개월" if korean else f"{months:.1f} mo"
        left, right = max(-.5, start - .5) + .35, end + .15
        width = (right - left) * spacing
        text_width = renderer.get_text_width_height_descent(label, font, False)[0]
        if width < text_width + 6:
            continue
        half_label = (text_width / 2 + 3) / spacing
        if upper - lower < 2 * half_label:
            continue
        center = max(lower + half_label, min(upper - half_label, (left + right) / 2))
        lane = next((i for i, limit in enumerate(lane_ends)
                     if limit + 6 / spacing <= min(left, center - half_label)), None)
        if lane is None:
            continue
        lane_ends[lane] = max(right, center + half_label)
        axis = ax.get_xaxis_transform()
        color = "#22604c"
        inline = min(center - left, right - center) >= half_label + 10 / spacing
        label_y = .95 - .074 * lane
        arrow_y = label_y if inline else label_y - .025
        ax.annotate("", (right, arrow_y), (left, arrow_y), xycoords=axis, textcoords=axis,
                    arrowprops={"arrowstyle": "<->" if start >= 0 else "->", "color": color,
                                "lw": .75, "shrinkA": 0, "shrinkB": 0}, zorder=4)
        ax.text(center, label_y, label, transform=axis, color=color, fontproperties=font,
                ha="center", va="center", zorder=5,
                bbox={"facecolor": "#e4f4eb", "edgecolor": "none", "pad": 1})


def draw_chart(path: Path, bars: dict, dates: list[str], *, compact=False,
               sessions=SESSION_COUNT, lines=((50, "#17559d"), (150, "#a55e00"), (200, "#7439a1")),
               alignment_bands=()):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle
    import numpy as np

    closes = np.array([bars.get(day, [np.nan] * 4)[3] for day in dates])
    first = max(0, len(dates) - sessions)
    indices = np.arange(first, len(dates))
    fig = Figure(figsize=(4.4, 3.15) if compact else (9, 3.75), dpi=145, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for start, end, *_ in alignment_bands:
        ax.axvspan(max(-.5, start - .5), end + .5, facecolor="#e4f4eb", linewidth=0, zorder=0)
    ranges = []
    for i in indices:
        row = bars.get(dates[i])
        if not row:
            continue
        opened, high, low, close = row
        color = "#17836c" if close >= opened else "#c34758"
        x = i - first
        ranges.append(([(x, low), (x, high)], color))
        ax.add_patch(Rectangle((x - .31, min(opened, close)), .62, max(abs(close-opened), close*.00035),
                               facecolor=color, linewidth=0, zorder=2))
    ax.add_collection(LineCollection([points for points, _ in ranges], colors=[c for _, c in ranges], linewidth=.67))
    for period, color in lines:
        line = [average(closes, period, i+1) if i+1 >= period else np.nan for i in indices]
        ax.plot(indices-first, line, color=color, linewidth=1.6, zorder=3)
    ticks = np.linspace(0, len(indices)-1, min(4 if compact else 6, len(indices)), dtype=int)
    ax.set_xticks(ticks, [dates[first+i][:7].replace("-", ".") for i in ticks])
    labels = ax.get_xticklabels()
    labels[0].set_horizontalalignment("left")
    labels[-1].set_horizontalalignment("right")
    ax.set_xlim(-2, len(indices)+1)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    ax.set_ylabel("USD", color="#536174", fontsize=9)
    ax.grid(axis="y", color="#e6ecf2", linewidth=.7)
    ax.tick_params(length=0, colors="#536174", labelsize=9, pad=7)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.subplots_adjust(left=.035, right=.83 if compact else .9, top=.96, bottom=.13 if compact else .12)
    if alignment_bands:
        draw_alignment_labels(ax, alignment_bands, compact)
    fig.savefig(path)


def build_snapshot(histories: dict):
    observed = [max(bars) for bars in histories.values() if bars]
    if not observed:
        raise RuntimeError("사용 가능한 미국 ETF 일봉이 없습니다.")
    # Compare returns on the same completed market session when a feed arrives late.
    common = set.intersection(*(set(bars) for bars in histories.values()))
    as_of = max(common) if common else max(observed)
    dates = sorted({day for bars in histories.values() for day in bars if day <= as_of})
    adjusted = {ticker: adjusted_bars(ticker, bars, as_of) for ticker, bars in histories.items()}
    measured = {ticker: measure(bars, dates) for ticker, bars in adjusted.items()}
    eligible = [row["return"] for row in measured.values() if row is not None]
    # Use the fixed comparison universe, regardless of the active UI filter.
    rows = []
    for ticker, name, sector, level in FUNDS:
        row = {"ticker": ticker, "name": name, "sector": sector, "level": level}
        measurement = measured.get(ticker)
        if measurement and len(eligible) == len(FUNDS):
            value = measurement["return"]
            peers = eligible.copy()
            peers.remove(value)
            rank = peer_percentile(value, peers)
            checks = measurement["checks"] + [(rank >= 70, f"{rank:.1f} 백분위")]
            row.update(rs=round(rank, 1), checks=checks, score=sum(ok for ok, _ in checks))
        elif measurement:
            checks = measurement["checks"] + [(None, "비교 대상 일봉 일부 미수신")]
            row.update(checks=checks)
        rows.append(row)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUT_DIR) as staging:
        stage = Path(staging)
        for row in rows:
            ticker = row["ticker"]
            if not measured.get(ticker):
                continue
            file = f"{ticker}.png"
            draw_chart(stage / file, adjusted[ticker], dates)
            row["chart"] = file
            mobile_file = f"{ticker}-mobile.png"
            draw_chart(stage / mobile_file, adjusted[ticker], dates, compact=True)
            row["mobileChart"] = mobile_file
            row["from"] = dates[-SESSION_COUNT]
        payload = {"date": as_of, "rules": RULES, "rankCount": len(eligible), "funds": rows}
        snapshot = stage / "snapshot.js"
        snapshot.write_text("window.KD_US_MMT=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n",
                            encoding="utf-8")
        for image in stage.glob("*.png"):
            image.replace(OUT_DIR / image.name)
        snapshot.replace(OUT_DIR / snapshot.name)
    print(f"[미국 MMT] {as_of} ET · {len(eligible)}/{len(rows)}개 · 충족 {sum(r.get('score') == 8 for r in rows)}개")


def main(cache_only=False):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    today = dt.datetime.now(NY).date()
    histories = {}
    with requests.Session() as session:
        for ticker, *_ in FUNDS:
            path = CACHE_DIR / f"{ticker}.ndjson"
            try:
                bars = read_bars(path.read_text(), ticker) if cache_only and path.exists() else (
                    {} if cache_only else update_bars(session, ticker, path, today)
                )
            except (OSError, ValueError, KeyError, requests.RequestException) as error:
                print(f"[미국 MMT] {ticker} 조회 실패: {error}")
                bars = read_bars(path.read_text(), ticker) if path.exists() else {}
            if bars:
                histories[ticker] = bars
    build_snapshot(histories)
    from us_weekly import build_weekly

    build_weekly(histories, cache_only=cache_only)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="미국 업종 ETF MMT 갱신")
    parser.add_argument("--cache-only", action="store_true", help="저장된 일봉으로만 재계산")
    main(parser.parse_args().cache_only)
