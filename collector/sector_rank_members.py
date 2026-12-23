"""Publish the price eligibility and starting market caps behind sector ranks."""

import csv
import json
from collections import defaultdict

import numpy as np

import config as C
from sector_rank_history import write_history_file


class RankMemberInputs:
    def __init__(self, ranks, names, middle, major, industries=None):
        self.ranks = ranks
        tickers = sorted({ticker for members in middle.values() for ticker in members})
        self.panel_indices = ranks.tickers.get_indexer(tickers)
        lookup = {ticker: index for index, ticker in enumerate(tickers)}
        display_names = {}
        for path in (C.INDUSTRY_CLASSIFICATION,):
            if path.exists():
                with path.open(encoding="utf-8") as file:
                    for row in csv.DictReader(file):
                        if row.get("name"):
                            display_names[row["ticker"].strip().zfill(6)] = row["name"].strip()
        for ticker, name in names.items():
            if name and name != ticker:
                display_names[ticker] = name
        self.catalog = {
            "stocks": [[ticker, display_names.get(ticker, ticker)] for ticker in tickers],
            "groups": {
                level: {name: sorted(lookup[ticker] for ticker in members) for name, members in group.items()}
                for level, group in (("middle", middle), ("major", major), ("industry", industries or {}))
            },
        }
        self.cache = {}

    def rows(self, days):
        return {day: self.row(day) for day in sorted(set(days))}

    def row(self, day):
        if day not in self.cache:
            index = self.ranks.positions[day]
            positions = self.panel_indices
            eligible = (positions >= 0) & np.isfinite(self.ranks.levels[index, positions])
            caps = self.ranks.caps[index, positions]
            # Null means the price is unavailable. Zero preserves a valid closing
            # price on the end date even if that date's market cap is unavailable.
            self.cache[day] = [
                round(float(cap), 1) if valid and np.isfinite(cap) and cap > 0 else 0 if valid else None
                for cap, valid in zip(caps, eligible)
            ]
        return self.cache[day]


def write_rank_members(out_dir, revision, catalog, rows):
    folder = out_dir / "rank-members"
    folder.mkdir(parents=True, exist_ok=True)
    catalog_prefix = ("window.KD_RANK_MEMBER_CATALOGS=window.KD_RANK_MEMBER_CATALOGS||{};"
                      f"window.KD_RANK_MEMBER_CATALOGS[{json.dumps(revision)}]=")
    write_history_file(folder / f"catalog-{revision}.js", catalog_prefix, catalog)
    months = defaultdict(dict)
    for day, caps in rows.items():
        months[day[:7]][day] = caps
    for month, days in months.items():
        file = folder / f"{month}.js"
        prefix = ("window.KD_RANK_MEMBER_MONTHS=window.KD_RANK_MEMBER_MONTHS||{};"
                  f"window.KD_RANK_MEMBER_MONTHS[{json.dumps(month)}]=")
        saved = json.loads(file.read_text(encoding="utf-8").removeprefix(prefix).removesuffix(";")) if file.exists() else {}
        for day, caps in days.items():
            saved.setdefault(day, {})[revision] = caps
        write_history_file(file, prefix, saved)
