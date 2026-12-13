"""
Performance metrics helpers and persistence of backtest summaries.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from backtesting.engine import BacktestResult, compute_metrics

SUMMARY_PATH = Path("/tmp/btc_adviser_backtest_summary.json")


def save_backtest_summary(result: BacktestResult) -> None:
    data = {
        "metrics": result.metrics,
        "params": result.params,
        "n_trades": len(result.trades),
    }
    SUMMARY_PATH.write_text(json.dumps(data, indent=2, default=str))


def load_latest_backtest_summary() -> Optional[Dict[str, Any]]:
    if not SUMMARY_PATH.exists():
        return None
    try:
        return json.loads(SUMMARY_PATH.read_text())
    except Exception:
        return None


def walk_forward_splits(
    n_bars: int,
    train_ratio: float = 0.7,
    n_splits: int = 3,
) -> list:
    """
    Simple expanding-window walk-forward split indices.
    Returns list of (train_end, test_start, test_end).
    """
    if n_bars < 100:
        return [(int(n_bars * train_ratio), int(n_bars * train_ratio), n_bars)]

    test_size = int(n_bars * (1 - train_ratio) / n_splits)
    splits = []
    train_end = int(n_bars * train_ratio)
    for i in range(n_splits):
        test_start = train_end
        test_end = min(test_start + test_size, n_bars)
        if test_end <= test_start:
            break
        splits.append((train_end, test_start, test_end))
        train_end = test_end  # expanding
    return splits
