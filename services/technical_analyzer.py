"""
Technical analysis engine with multi-timeframe support.
Phase 1: Core indicators + basic multi-TF trend assessment.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

try:
    import pandas_ta as pta
except ImportError:
    pta = None

import ta

logger = logging.getLogger(__name__)


class TechnicalAnalyzer:
    """Compute technical indicators and multi-timeframe structure."""

    def __init__(self):
        self.min_bars = 50  # absolute minimum for meaningful indicators

    def _ensure_df(self, df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty or len(df) < self.min_bars:
            raise ValueError(f"Insufficient data: need >= {self.min_bars} bars")
        required = {"open", "high", "low", "close", "volume"}
        if not required.issubset(set(df.columns)):
            raise ValueError(f"DataFrame missing columns: {required - set(df.columns)}")
        return df.copy()

    def compute_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add standard technical indicators to the OHLCV DataFrame.
        Uses closed candles only (caller responsibility).
        """
        df = self._ensure_df(df)

        # Trend
        df["ema_20"] = ta.trend.ema_indicator(df["close"], window=20)
        df["ema_50"] = ta.trend.ema_indicator(df["close"], window=50)
        df["ema_200"] = ta.trend.ema_indicator(df["close"], window=200)
        df["adx"] = ta.trend.adx(df["high"], df["low"], df["close"], window=14)

        # Momentum
        df["rsi"] = ta.momentum.rsi(df["close"], window=14)
        macd = ta.trend.MACD(df["close"])
        df["macd"] = macd.macd()
        df["macd_signal"] = macd.macd_signal()
        df["macd_hist"] = macd.macd_diff()

        # Volatility
        df["atr"] = ta.volatility.average_true_range(df["high"], df["low"], df["close"], window=14)
        bb = ta.volatility.BollingerBands(df["close"], window=20, window_dev=2)
        df["bb_upper"] = bb.bollinger_hband()
        df["bb_mid"] = bb.bollinger_mavg()
        df["bb_lower"] = bb.bollinger_lband()
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"].replace(0, np.nan)

        # Volume
        df["vol_ma"] = df["volume"].rolling(20).mean()
        df["rvol"] = df["volume"] / df["vol_ma"].replace(0, np.nan)

        # Simple VWAP approximation (session-agnostic rolling)
        typical = (df["high"] + df["low"] + df["close"]) / 3
        df["vwap"] = (typical * df["volume"]).cumsum() / df["volume"].cumsum().replace(0, np.nan)

        return df

    def analyze_single_timeframe(self, df: pd.DataFrame, timeframe: str) -> Dict[str, Any]:
        """Produce a structured technical summary for one timeframe."""
        try:
            df = self.compute_indicators(df)
        except ValueError as e:
            return {
                "timeframe": timeframe,
                "status": "insufficient_data",
                "error": str(e),
                "trend": "UNKNOWN",
                "momentum": "UNKNOWN",
            }

        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else last

        # Trend direction
        trend = "NEUTRAL"
        if last["close"] > last["ema_20"] > last["ema_50"]:
            trend = "BULLISH"
        elif last["close"] < last["ema_20"] < last["ema_50"]:
            trend = "BEARISH"
        elif last["close"] > last["ema_50"]:
            trend = "BULLISH_WEAK"
        elif last["close"] < last["ema_50"]:
            trend = "BEARISH_WEAK"

        # Higher-timeframe bias with EMA200
        ema200_bias = "NEUTRAL"
        if not pd.isna(last["ema_200"]):
            if last["close"] > last["ema_200"]:
                ema200_bias = "BULLISH"
            else:
                ema200_bias = "BEARISH"

        # Momentum
        momentum = "NEUTRAL"
        if last["rsi"] > 55 and last["macd_hist"] > 0:
            momentum = "BULLISH"
        elif last["rsi"] < 45 and last["macd_hist"] < 0:
            momentum = "BEARISH"

        overbought = bool(last["rsi"] > 70)
        oversold = bool(last["rsi"] < 30)

        # ADX strength
        adx_val = float(last["adx"]) if not pd.isna(last["adx"]) else 0.0
        trend_strength = "WEAK"
        if adx_val >= 25:
            trend_strength = "STRONG"
        elif adx_val >= 20:
            trend_strength = "MODERATE"

        # Volatility state
        bb_width = float(last["bb_width"]) if not pd.isna(last["bb_width"]) else None
        atr = float(last["atr"]) if not pd.isna(last["atr"]) else None

        # Basic divergence detection (price vs RSI) – simplified
        divergence = None
        if len(df) >= 30:
            price_higher = last["close"] > df["close"].iloc[-10]
            rsi_lower = last["rsi"] < df["rsi"].iloc[-10]
            price_lower = last["close"] < df["close"].iloc[-10]
            rsi_higher = last["rsi"] > df["rsi"].iloc[-10]
            if price_higher and rsi_lower:
                divergence = "BEARISH_DIVERGENCE"
            elif price_lower and rsi_higher:
                divergence = "BULLISH_DIVERGENCE"

        return {
            "timeframe": timeframe,
            "status": "ok",
            "last_close": float(last["close"]),
            "ema_20": float(last["ema_20"]) if not pd.isna(last["ema_20"]) else None,
            "ema_50": float(last["ema_50"]) if not pd.isna(last["ema_50"]) else None,
            "ema_200": float(last["ema_200"]) if not pd.isna(last["ema_200"]) else None,
            "rsi": float(last["rsi"]) if not pd.isna(last["rsi"]) else None,
            "macd": float(last["macd"]) if not pd.isna(last["macd"]) else None,
            "macd_signal": float(last["macd_signal"]) if not pd.isna(last["macd_signal"]) else None,
            "macd_hist": float(last["macd_hist"]) if not pd.isna(last["macd_hist"]) else None,
            "adx": adx_val,
            "atr": atr,
            "bb_width": bb_width,
            "rvol": float(last["rvol"]) if not pd.isna(last["rvol"]) else None,
            "vwap": float(last["vwap"]) if not pd.isna(last["vwap"]) else None,
            "trend": trend,
            "ema200_bias": ema200_bias,
            "momentum": momentum,
            "trend_strength": trend_strength,
            "overbought": overbought,
            "oversold": oversold,
            "divergence": divergence,
            "price_vs_vwap": (
                "ABOVE" if last["close"] > last["vwap"] else "BELOW"
                if not pd.isna(last["vwap"])
                else "UNKNOWN"
            ),
        }

    def multi_timeframe_analysis(
        self, ohlcv_dict: Dict[str, pd.DataFrame]
    ) -> Dict[str, Any]:
        """
        Analyze multiple timeframes and produce an aggregated view.
        Suggested hierarchy: 1D (major) → 4H (main) → 1H (setup) → 15M (timing)
        """
        results = {}
        for tf, df in ohlcv_dict.items():
            if df is not None and not df.empty:
                results[tf] = self.analyze_single_timeframe(df, tf)
            else:
                results[tf] = {
                    "timeframe": tf,
                    "status": "missing",
                    "trend": "UNKNOWN",
                    "momentum": "UNKNOWN",
                }

        # Aggregate higher-timeframe bias
        higher_tf_score = 0.0  # positive = bullish, negative = bearish
        weights = {"1d": 0.4, "4h": 0.35, "1h": 0.2, "15m": 0.05}
        notes = []

        for tf, w in weights.items():
            r = results.get(tf, {})
            trend = r.get("trend", "UNKNOWN")
            if "BULLISH" in trend:
                higher_tf_score += w
            elif "BEARISH" in trend:
                higher_tf_score -= w
            if r.get("status") != "ok":
                notes.append(f"{tf} data incomplete")

        # Conflict detection
        trends = [results.get(tf, {}).get("trend", "UNKNOWN") for tf in ["1d", "4h", "1h"]]
        bullish_count = sum(1 for t in trends if "BULLISH" in t)
        bearish_count = sum(1 for t in trends if "BEARISH" in t)
        conflicting = bullish_count > 0 and bearish_count > 0

        primary_bias = "NEUTRAL"
        if higher_tf_score > 0.25:
            primary_bias = "BULLISH"
        elif higher_tf_score < -0.25:
            primary_bias = "BEARISH"

        return {
            "timeframes": results,
            "higher_tf_score": round(higher_tf_score, 3),
            "primary_bias": primary_bias,
            "conflicting_timeframes": conflicting,
            "notes": notes,
        }
