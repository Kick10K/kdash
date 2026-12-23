"""Publish the grouping and review coverage of the active industry registry."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import config as C


def write_group_files(registry, taxonomy):
    active = {row["code"] for row in registry if row["code"]}
    groups = defaultdict(list)
    industries = {}
    for code, row in taxonomy.items():
        if code in active:
            groups[row["major"]].append(row["leaf"])
            industries[row["leaf"]] = row["industry"]
    def script(name, variable, value):
        (C.ROOT / "docs" / name).write_text(
            f"window.{variable}=" + json.dumps(value, ensure_ascii=False, indent=2) + ";\n",
            encoding="utf-8")
    script("sector-groups.js", "KD_SECTOR_GROUPS", groups)
    script("industry-groups.js", "KD_INDUSTRY_GROUPS", {
        "parents": industries,
        "statuses": dict(Counter(row["status"] for row in registry)),
        "stocks": len(registry),
        "sectors": len(active),
        "defined": len(taxonomy),
        "asOf": max(row["as_of"] for row in registry),
    })


def main():
    def rows(path: Path):
        with path.open(encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    write_group_files(rows(C.INDUSTRY_CLASSIFICATION),
                      {row["code"]:row for row in rows(C.INDUSTRY_TAXONOMY)})


if __name__ == "__main__":
    main()
