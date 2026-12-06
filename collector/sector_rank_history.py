"""Publish the compact rank history used by the Korean dashboard."""

import argparse
import json
from pathlib import Path

PREFIX = "window.KD_SECTOR_RANKS="


def rank_snapshot(data, prior_sessions):
    values = [
        [row["sector"], row["rank"], row["mk"], row["r"]["5"], row["ex"]["5"],
         row["r"]["20"], row["ex"]["20"]]
        for row in data["sectors"]
    ]
    return [prior_sessions, data.get("sector_classification_revision"), values]


def write_rank_history(folder, changed=None):
    target = folder / "sector-ranks.js"
    if changed is not None and target.exists():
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
    encoded = json.dumps(history, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    temporary = target.with_suffix(".tmp")
    temporary.write_text(f"{PREFIX}{encoded};", encoding="utf-8")
    temporary.replace(target)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder", type=Path)
    write_rank_history(args.parse_args().folder)
