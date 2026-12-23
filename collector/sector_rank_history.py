"""Publish the compact rank history used by the Korean dashboard."""

import argparse
import csv
import json
from pathlib import Path

PREFIX = "window.KD_SECTOR_RANKS="


def major_sector_members(members, groups_file):
    source = groups_file.read_text(encoding="utf-8")
    groups = json.loads(source.split("=", 1)[1].strip().removesuffix(";"))
    parents = {child: parent for parent, children in groups.items() for child in children}
    major = {parent: set() for parent in groups}
    for sector, tickers in members.items():
        major.setdefault(parents.get(sector, "기타 업종"), set()).update(tickers)
    return {parent: sorted(tickers) for parent, tickers in major.items()}


def industry_sector_members(members, taxonomy_file):
    with taxonomy_file.open(encoding="utf-8") as handle:
        parents = {row["leaf"]: row["industry"] for row in csv.DictReader(handle)}
    industries = {}
    for sector, tickers in members.items():
        industries.setdefault(parents[sector], set()).update(tickers)
    return {name: sorted(tickers) for name, tickers in industries.items()}


def compact_ranks(rows):
    return [
        [row["sector"], row["rank"], row["mk"], row["r"]["5"], row["ex"]["5"],
         row["r"]["20"], row["ex"]["20"]]
        for row in rows
    ]


def rank_snapshot(data, prior_sessions):
    if "sector_weighted_ranks" in data:
        _, *snapshot = data["sector_weighted_ranks"]
        return [prior_sessions, *snapshot]
    return with_monthly(
        [prior_sessions, data.get("sector_classification_revision"), compact_ranks(data["sectors"]),
         compact_ranks(data.get("sectors_major", []))],
        data.get("sector_monthly_base"), data.get("sector_monthly_returns", ({}, {})))


def with_monthly(snapshot, base, returns):
    levels = [
        [[*row[:7], values.get(row[0])] for row in rows]
        for rows, values in zip(snapshot[2:4], returns)
    ]
    return [*snapshot[:2], *levels, base]


def write_history_file(target, prefix, history):
    encoded = json.dumps(history, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    temporary = target.with_suffix(".tmp")
    temporary.write_text(f"{prefix}{encoded};", encoding="utf-8")
    temporary.replace(target)


def write_rank_history(folder, changed=None):
    target = folder / "sector-ranks.js"
    if target.exists():
        history = json.loads(target.read_text(encoding="utf-8").removeprefix(PREFIX).removesuffix(";"))
    else:
        history = {}
    published = sorted(folder.glob("????-??-??.js"))
    dates = {path.stem for path in published}
    history.update(changed or {})
    history = {day: snapshot for day, snapshot in history.items() if day in dates}
    for i, path in enumerate(published):
        if path.stem not in history:
            raw = path.read_text(encoding="utf-8").split("']=", 1)[1].removesuffix(";")
            data = json.loads(raw)
            history[path.stem] = rank_snapshot(data, min(i, 20))
    write_history_file(target, PREFIX, history)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder", type=Path)
    write_rank_history(args.parse_args().folder)
