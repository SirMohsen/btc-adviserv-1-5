"""
Strategy definitions used by the backtester.
Kept deliberately simple and transparent for Phase 3.
"""

from __future__ import annotations

from typing import Any, Dict

import pandas as pd

from backtesting.engine import BacktestEngine, BacktestResult


def run_default_strategy(
    df: pd.DataFrame,
    timeframe: str = "1h",
    **kwargs,
) -> BacktestResult:
    """
    Run the default ATR + EMA/MACD/RSI strategy that mirrors the live adviser.
    """
    engine = BacktestEngine(**kwargs)
    return engine.run(df, timeframe=timeframe)


def generate_synthetic_ohlcv(
    n_bars: int = 2000,
    start_price: float = 40000.0,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Generate realistic synthetic BTC-like OHLCV for offline testing
    when exchange APIs are unreachable.
    """
    import numpy as np

    rng = np.random.default_rng(seed)
    # Geometric Brownian Motion with occasional jumps
    dt = 1.0
    mu = 0.00005
    sigma = 0.012
    returns = rng.normal(mu, sigma, n_bars)
    # Add a few trend regimes
    for start, length, drift in [(200, 300, 0.001), (800, 250, -0.0008), (1400, 200, 0.0006)]:
        if start + length < n_bars:
            returns[start : start + length] += drift

    close = start_price * np.exp(np.cumsum(returns))
    high = close * (1 + rng.uniform(0.001, 0.008, n_bars))
    low = close * (1 - rng.uniform(0.001, 0.008, n_bars))
    open_ = np.roll(close, 1)
    open_[0] = start_price
    volume = rng.uniform(100, 2000, n_bars) * (1 + np.abs(returns) * 50)

    timestamps = pd.date_range("2023-01-01", periods=n_bars, freq="1h", tz="UTC")
    df = pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }
    )
    return df
