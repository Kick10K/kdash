"""Publish dated memory spot observations from the public DRAMeXchange tables."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "data" / "industry" / "memory"
SOURCE = "https://www.dramexchange.com/"
ARCHIVE_DATE = "2026-11-18"
CHART_DAYS = 365
TAIPEI = ZoneInfo("Asia/Taipei")
SEOUL = ZoneInfo("Asia/Seoul")
SPOT_PRODUCTS = {
    "DRAM Spot Price": {"DDR5 16Gb (2Gx8) 4800/5600": "DRAM 현물", "DDR4 8Gb (1Gx8) 3200": "DRAM 현물"},
    "Wafer Spot Price": {"512Gb TLC": "NAND 웨이퍼 현물", "256Gb TLC": "NAND 웨이퍼 현물"},
    "Module Spot Price": {"DDR5 UDIMM 16GB 4800/5600": "DRAM 모듈 현물", "DDR5 RDIMM 32GB 4800/5600": "DRAM 모듈 현물"},
    "Flash Spot Price": {"MLC 64Gb 8GBx8": "NAND 칩 현물"},
}
CONTRACT_PRODUCTS = {
    "DDR4 16GB SO-DIMM": "DRAM 고정거래가",
    "DDR5 8GB SO-DIMM": "DRAM 고정거래가",
    "NAND 128Gb 16Gx8 MLC": "NAND 고정거래가",
}
CONTRACT_PAGES = {
    "DRAM 고정거래가": "https://www.trendforce.com/price/dram/dram_contract",
    "NAND 고정거래가": "https://www.trendforce.com/price/flash/flash_contract",
}

# Starting observations transcribed from the archived November 18 report.
SEED = {
    "DDR5 16Gb (2Gx8) 4800/5600": {"2026-11-17T18:10": {"usd": 60.333, "change": 0.0}},
    "DDR4 8Gb (1Gx8) 3200": {"2026-11-17T18:10": {"usd": 44.250, "change": -0.24}},
    "512Gb TLC": {"2026-11-09T14:40": {"usd": 14.267, "change": -11.67}},
    "256Gb TLC": {"2026-11-09T14:40": {"usd": 18.142, "change": -1.21}},
}


def read_quotes(html, now):
    soup = BeautifulSoup(html, "html.parser")
    groups = {}
    for body in soup.select("#tb_NationalDramSpotPrice, #tb_ModuleSpotPrice, #tb_NationalFlashSpotPrice"):
        clock = body.find_parent("table").find_previous("span", class_="tab_time")
        if clock is None:
            continue
        heading = clock.find_parent("table").get_text(" ", strip=True).split("Last Update", 1)[0].strip()
        if heading not in SPOT_PRODUCTS:
            continue
        try:
            stamp = re.search(r"([A-Za-z]{3})\s*\.?\s*(\d{1,2})\s+(\d{4})\s+(\d{2}:\d{2})\s*\(GMT\+8\)",
                              clock.get_text(" ", strip=True))
            if stamp is None:
                raise ValueError("missing source timestamp")
            month, day, year, time = stamp.groups()
            month_number = ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(month) + 1)
            observed = datetime.fromisoformat(f"{year}-{month_number:02}-{int(day):02}T{time}").replace(tzinfo=TAIPEI)
            if observed > now:
                raise ValueError("source observation is in the future")
            rows = [[cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"], recursive=False)]
                    for row in body.find_all("tr", recursive=False)]
            headers, *rows = rows
            average = headers.index("Session Average")
            change = headers.index("Session Change" if heading in ("DRAM Spot Price", "Flash Spot Price") else "Average Change")
            values = {}
            for row in rows:
                if not row or row[0] not in SPOT_PRODUCTS[heading]:
                    continue
                price = row[average].replace(",", "")
                fluctuation = row[change].removesuffix("%").strip()
                if not re.fullmatch(r"\d+(?:\.\d+)?", price) or float(price) <= 0:
                    raise ValueError(f"invalid price for {row[0]}")
                if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", fluctuation):
                    raise ValueError(f"invalid change for {row[0]}")
                values[row[0]] = (observed.isoformat(timespec="minutes")[:16],
                                  {"usd": float(price), "change": float(fluctuation)})
            if set(values) != set(SPOT_PRODUCTS[heading]):
                raise ValueError("missing product")
            groups[heading] = values
        except (ValueError, IndexError) as error:
            print(f"{heading}: {error}", file=sys.stderr)
    return groups



def read_contract_quotes(path, now):
    if path is None:
        return {}
    entries = json.loads(path.read_text(encoding="utf-8"))
    result = {}
    for item, row in entries.items():
        market = CONTRACT_PRODUCTS.get(item)
        stamp, price, change = row["observed"], row["usd"], row["change"]
        if (not market or row["source"] != CONTRACT_PAGES[market] or
                not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", stamp) or
                datetime.fromisoformat(stamp).replace(tzinfo=TAIPEI) > now or
                not math.isfinite(price) or price <= 0 or not math.isfinite(change)):
            raise ValueError(f"invalid public contract quote: {item}")
        result[item] = (stamp, {"usd": price, "change": change, "source": row["source"]})
    return result


def write_atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(content.encode("utf-8") if isinstance(content, str) else content)
        temporary = Path(file.name)
    temporary.chmod(0o644)
    temporary.replace(path)


def chart_points(history, item, day):
    cutoff = (day - timedelta(days=CHART_DAYS)).isoformat()
    # Use the last published observation on days with more than one captured session.
    daily = {stamp[:10]: quote["usd"] for stamp, quote in sorted(history[item].items())
             if cutoff <= stamp[:10] <= day.isoformat()}
    return [(date.fromisoformat(day_key), price) for day_key, price in daily.items()]


def make_chart(history, day):
    from io import BytesIO

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    from matplotlib import pyplot as plt

    figure, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
    for ax, (heading, products) in zip(axes, SPOT_PRODUCTS.items()):
        for color, item in zip(("#275ea6", "#ad580b"), products):
            points = chart_points(history, item, day)
            if not points:
                continue
            dates, prices = zip(*points)
            ax.scatter(dates, prices, color=color, s=19, zorder=3, label=f"{item} ({len(points)})")
            for (left_date, left_price), (right_date, right_price) in zip(points, points[1:]):
                if (right_date - left_date).days <= 21:
                    ax.plot([left_date, right_date], [left_price, right_price], color=color, alpha=.78)
        ax.set_ylabel("USD")
        ax.set_title(heading, loc="left", fontsize=11, fontweight="bold")
        ax.legend(loc="upper left", fontsize=8, frameon=False)
        ax.grid(axis="y", alpha=.25)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xlim(day - timedelta(days=CHART_DAYS + 3), day + timedelta(days=3))
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    axes[-1].set_xlabel("Observation date (GMT+8)")
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=160)
    plt.close(figure)
    return buffer.getvalue()


def make_report(history, now, new_products):
    day = now.date().isoformat()
    label = f"{day} {now:%H:%M} KST"
    rows = []
    for heading, products in (*SPOT_PRODUCTS.items(), ("Contract Price", CONTRACT_PRODUCTS)):
        for item, market in products.items():
            if not history.get(item):
                continue
            stamp = max(history[item])
            quote = history[item][stamp]
            change = quote["change"]
            css = "change-down" if change < 0 else "change-up" if change > 0 else "change-flat"
            if quote.get("source") and "T" not in stamp:
                comparison = "공개 주간 자료 대비"
            elif heading in ("DRAM Spot Price", "Flash Spot Price"):
                comparison = "직전 세션 대비"
            else:
                comparison = "원문 Average Change"
            timestamp = stamp + "+08:00" if "T" in stamp else stamp
            observed = f'<time datetime="{timestamp}">{stamp.replace("T", " ")}</time>'
            if source := quote.get("source"):
                observed = f'<a href="{escape(source, quote=True)}" target="_blank" rel="noopener">{observed}</a>'
            rows.append(
                f'<tr><td>{escape(item)}</td><td data-label="시장">{market}</td>'
                f'<td data-label="평균 가격" class="number">${quote["usd"]:.3f}</td>'
                f'<td data-label="등락률" class="{css}">{change:+.2f}%'
                f'<small class="price-detail">{comparison}</small></td>'
                f'<td data-label="관측일·시각">{observed}</td></tr>'
            )
    image = f"data/industry/memory/{day}-prices.png"
    names = ", ".join(sorted(new_products))
    start = (now.date() - timedelta(days=CHART_DAYS)).isoformat()
    return {
        "date": day,
        "headline": "메모리 공개 가격 업데이트",
        "asof": f"확인 시각 {label}",
        "summary": f"새로 기록한 품목은 {escape(names)}입니다. 표에는 각 품목의 최근 공개 가격과 공시 시각을 표시합니다.",
        "scores": "",
        "panels": {
            "overview": '<div class="section"><h3 class="section-title">최근 1년 공개 현물가</h3>'
            f'<p class="section-note">{start}~{day} · 미국 달러 · 같은 규격의 공개 가격표·주간 가격 발표에서 확인한 관측값입니다.</p>'
            f'<figure class="chart-frame"><div class="chart-scroll" role="region" aria-label="현물가 차트" tabindex="0">'
            f'<img src="{image}" width="1600" height="960" alt="DRAM과 NAND 웨이퍼의 공개 현물 평균 호가, 달러 단위"></div>'
            '<figcaption class="chart-caption">점은 실제 관측값입니다. 21일을 넘는 관측 공백은 선을 끊었습니다. '
            f'<a href="{image}" target="_blank" rel="noopener">원본 차트 열기</a></figcaption></figure></div>'
            '<div class="section"><h3 class="section-title">품목별 최신 공개 가격</h3>'
            '<p class="section-note">미국 달러 · 관측 시각은 GMT+8</p><div class="price-table-wrap"><table>'
            '<thead><tr><th scope="col">품목</th><th scope="col">시장</th><th scope="col">평균 가격</th>'
            '<th scope="col">등락률·기준</th><th scope="col">관측일·시각</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div></div>",
            "drivers": '<div class="section"><h3 class="section-title">현물가 해석 범위</h3>'
            '<div class="report-body"><p>현물가, 모듈 현물가, 고정거래가는 각 가격표와 공시 주기가 다릅니다. 품목별 관측일을 함께 표시합니다.</p>'
            f'<p><a href="?date={ARCHIVE_DATE}">2026년 11월 18일 업황 점수와 판단 근거</a></p></div></div>',
            "sources": '<div class="section"><h3 class="section-title">공개 원문</h3><div class="report-body">'
            f'<p><a href="{SOURCE}" target="_blank" rel="noopener">TrendForce DRAMeXchange 현물 가격표</a></p>'
            f'<p><a href="{CONTRACT_PAGES["DRAM 고정거래가"]}">TrendForce DRAM 고정거래가</a> · '
            f'<a href="{CONTRACT_PAGES["NAND 고정거래가"]}">TrendForce NAND 고정거래가</a></p>'
            '<p>원문에 공개된 품목별 평균 가격과 관측일을 기록합니다. 회원 전용 새 가격의 수치를 확인할 수 없으면 마지막 공개값을 유지합니다.</p>'
            '<p><a href="data/industry/memory/spot-history.json">관측값과 개별 출처(JSON)</a></p>'
            '<p><a href="https://stockeasy.intellio.kr/market-analysis?tab=commodity" target="_blank" rel="noopener">스탁이지 원자재·메모리 차트 보기</a></p></div></div>',
        },
        "footer": f"가격 확인 {label} · 새 공개 관측값이 있을 때 날짜별 기록을 추가합니다.",
    }


def publish_chart_data(output, history):
    weekly = output / "weekly-reference.json"
    reference = json.loads(weekly.read_text(encoding="utf-8")) if weekly.exists() else {}
    data = {"history": history, "reference": reference}
    script = "window.KD_MEMORY_CHART_DATA = " + json.dumps(data, ensure_ascii=False, sort_keys=True,
                                                           separators=(",", ":")) + ";\n"
    path = output / "chart-data.js"
    if not path.exists() or path.read_text(encoding="utf-8") != script:
        write_atomic(path, script)


def update(output, now, html, contracts=None):
    path = output / "spot-history.json"
    history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else SEED
    groups = read_quotes(html, now)
    if not groups and not contracts:
        raise ValueError("DRAM과 NAND 공개 가격을 모두 확인할 수 없습니다.")
    for heading in set(SPOT_PRODUCTS) - set(groups):
        print(f"{heading}: 기존 관측값을 유지합니다.", file=sys.stderr)

    changed = set()
    for group in (*groups.values(), contracts or {}):
        for item, (stamp, quote) in group.items():
            records = history.setdefault(item, {})
            # A cached page must not displace a newer published observation.
            if stamp >= max(records, default="") and records.get(stamp) != quote:
                records[stamp] = quote
                changed.add(item)
    if not changed:
        publish_chart_data(output, history)
        print("새로 공개된 메모리 가격 관측값이 없습니다.")
        return False

    day = now.date().isoformat()
    entry = make_report(history, now, changed)
    dates = sorted({p.stem for p in output.glob("????-??-??.js")} | {day})
    write_atomic(output / f"{day}-prices.png", make_chart(history, now.date()))
    write_atomic(output / f"{day}.js", "window.KD_MEMORY_REPORTS ??= {};\n"
                 f"window.KD_MEMORY_REPORTS[{json.dumps(day)}] = "
                 f"{json.dumps(entry, ensure_ascii=False, indent=2)};\n")
    write_atomic(path, json.dumps(history, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    publish_chart_data(output, history)
    write_atomic(output / "dates.js", f"window.KD_MEMORY_REPORT_DATES = {json.dumps(dates)};\n")
    print(f"{day}: {len(changed)}개 품목의 공개 메모리 가격을 기록했습니다.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--contract-quotes", type=Path, help="공개 TrendForce 고정거래가 확인 결과 JSON")
    args = parser.parse_args()
    response = requests.get(SOURCE, timeout=20)
    response.raise_for_status()
    now = datetime.now(SEOUL)
    args.output.mkdir(parents=True, exist_ok=True)
    contracts = read_contract_quotes(args.contract_quotes, now)
    update(args.output, now, response.text, contracts)


if __name__ == "__main__":
    main()
