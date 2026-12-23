"""Capitalization-weighted price returns for the sector rank history."""

import numpy as np
import pandas as pd


def month_number(day):
    return int(day[:4]) * 12 + int(day[5:7]) - 1


class WeightedSectorRanks:
    def __init__(self, panel, middle, major, industries=None):
        self.positions = {day: i for i, day in enumerate(panel.dates)}
        self.dates = panel.dates
        self.month_ends = {month_number(day): i for i, day in enumerate(panel.dates)}
        self.tickers = panel.close.columns
        self.market_index = {key: values.to_numpy() for key, values in panel.index.items()}
        self.closes = panel.close.to_numpy()
        self.caps = panel.cap.reindex(columns=self.tickers).to_numpy()
        self.groups = [
            {name: np.flatnonzero(self.tickers.isin(members)) for name, members in group.items()}
            for group in (middle, major, industries or {})
        ]

        close = panel.close.where(panel.close.gt(0))
        previous = close.ffill().shift()
        price_return = close / previous - 1
        reported = panel.raw_ret.reindex_like(close) / 100
        # For discontinuities such as share consolidations, use the change from the
        # exchange's reference price. Use exact close ratios for normal sessions.
        adjusted = (close.shift().notna() & reported.gt(-1) &
                    (price_return - reported).abs().gt(.0006))
        levels = (1 + price_return.mask(adjusted, reported).fillna(0)).cumprod().where(close.notna())
        self.levels = levels.to_numpy()
        sma = levels.rolling(20, min_periods=5).mean()
        self.above = levels.gt(sma).where(sma.notna() & close.notna()).to_numpy(dtype=float)

    def snapshot(self, day, market, revision, prior_sessions):
        end = self.positions[day]
        month = month_number(day)
        bases = {
            "5": end - 5 if end >= 5 else None,
            "20": end - 20 if end >= 20 else None,
            "m1": self.month_ends.get(month - 1),
            "m3": self.month_ends.get(month - 3),
            "m6": self.month_ends.get(month - 6),
            "m2": self.month_ends.get(month - 2),
        }
        start_positions = [end - 3 if end >= 3 else None, *bases.values()]
        components = [self.components(end, start) for start in start_positions]
        kospi = np.array([market.get(ticker) == "KS" for ticker in self.tickers], dtype=bool)
        nearby = components[2] if bases["20"] is not None else components[0]
        levels = [self.rank_group(group, components, nearby, kospi, end, start_positions) for group in self.groups]
        base_dates = {key: self.dates[index] for key, index in bases.items() if index is not None}
        return [prior_sessions, revision, levels[0], levels[1], base_dates.get("m1"), base_dates, levels[2]]

    def components(self, end, start):
        if start is None:
            empty = np.zeros(len(self.tickers))
            return empty, empty
        with np.errstate(divide="ignore", invalid="ignore"):
            returns = (self.levels[end] / self.levels[start] - 1) * 100
        caps = self.caps[start]
        valid = (caps > 0) & np.isfinite(caps) & np.isfinite(returns)
        return np.where(valid, caps, 0), np.where(valid, returns, 0)

    def rank_group(self, group, components, nearby, kospi, end, starts):
        rows, diagnostics = [], []
        for name, members in group.items():
            returns = []
            for weights, changes in components:
                valid_weights = weights[members]
                returns.append(float(np.average(changes[members], weights=valid_weights))
                               if np.count_nonzero(valid_weights) >= 2 else None)
            if all(value is None for value in returns):
                continue
            benchmark_weights = nearby[0][members]
            market = ("KOSPI" if benchmark_weights[kospi[members]].sum() * 2 >= benchmark_weights.sum()
                      else "KOSDAQ")
            benchmark = self.market_index[market]
            excess = [value - (benchmark[end] / benchmark[start] - 1) * 100
                      if value is not None and np.isfinite(benchmark[start]) and benchmark[start] > 0
                      and np.isfinite(benchmark[end]) else None
                      for value, start in zip(returns[:3], starts)]
            breadth = self.above[end, members]
            current = breadth[np.isfinite(breadth)]
            diagnostics.append([excess[2], excess[1], excess[0], current.mean() if current.size else None])
            values = [returns[1], excess[1], returns[2], excess[2], *returns[3:]]
            rows.append([name, None, market, *(None if value is None else round(float(value), 4)
                                              for value in values)])

        if rows:
            scores = pd.DataFrame(diagnostics, dtype=float).rank(pct=True) @ np.array([.35, .30, .15, .20])
            eligible = sorted((i for i, score in enumerate(scores) if np.isfinite(score)),
                              key=lambda i: (-scores[i], rows[i][0]))
            for rank, i in enumerate(eligible, 1):
                rows[i][1] = rank
        return rows
