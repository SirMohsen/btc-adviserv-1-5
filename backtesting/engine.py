"""
Historical backtesting engine for the BTC Futures Adviser strategy.
Phase 3.

Important:
- No look-ahead bias: indicators and signals use only data available at bar close.
- Conservative same-bar SL/TP handling.
- Includes fees, funding approximation and slippage.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from services.technical_analyzer import TechnicalAnalyzer
from services.risk_manager import RiskManager

logger = logging.getLogger(__name__)


@dataclass
class Trade:
    entry_time: pd.Timestamp
    exit_time: Optional[pd.Timestamp]
    side: str  # LONG / SHORT
    entry_price: float
    exit_price: Optional[float]
    stop_loss: float
    take_profit: float
    size: float
    pnl: float = 0.0
    pnl_pct: float = 0.0
    fees: float = 0.0
    funding: float = 0.0
    exit_reason: str = ""
    bars_held: int = 0
    mfe: float = 0.0  # max favorable excursion (pct)
    mae: float = 0.0  # max adverse excursion (pct)


@dataclass
class BacktestResult:
    trades: List[Trade] = field(default_factory=list)
    equity_curve: List[float] = field(default_factory=list)
    timestamps: List[pd.Timestamp] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)
    metrics: Dict[str, Any] = field(default_factory=dict)


class BacktestEngine:
    """
    Simple event-driven backtester on a single OHLCV timeframe.
    Strategy logic mirrors the live signal engine at a simplified level
    (technical + ATR risk) so results remain interpretable.
    """

    def __init__(
        self,
        initial_equity: float = 10000.0,
        risk_per_trade: float = 0.01,
        fee_rate: float = 0.0004,
        slippage: float = 0.0005,
        atr_sl_mult: float = 1.5,
        atr_tp_mult: float = 3.0,
        min_bars: int = 60,
        max_hold_bars: int = 48,  # e.g. 48 x 1h = 2 days
    ):
        self.initial_equity = initial_equity
        self.risk_per_trade = risk_per_trade
        self.fee_rate = fee_rate
        self.slippage = slippage
        self.atr_sl_mult = atr_sl_mult
        self.atr_tp_mult = atr_tp_mult
        self.min_bars = min_bars
        self.max_hold_bars = max_hold_bars
        self.tech = TechnicalAnalyzer()

    def run(self, df: pd.DataFrame, timeframe: str = "1h") -> BacktestResult:
        """
        Run backtest on a DataFrame with columns:
        timestamp, open, high, low, close, volume
        """
        if df is None or len(df) < self.min_bars + 10:
            raise ValueError("Insufficient historical data for backtest")

        df = df.copy().reset_index(drop=True)
        if "timestamp" not in df.columns:
            raise ValueError("DataFrame must contain 'timestamp'")

        # Pre-compute indicators once (no look-ahead: we only read up to i)
        df = self.tech.compute_indicators(df)

        equity = self.initial_equity
        equity_curve = [equity]
        timestamps = [df.loc[0, "timestamp"]]
        trades: List[Trade] = []
        open_trade: Optional[Trade] = None

        for i in range(self.min_bars, len(df)):
            row = df.iloc[i]
            ts = row["timestamp"]
            high, low, close = float(row["high"]), float(row["low"]), float(row["close"])
            atr = float(row["atr"]) if not pd.isna(row["atr"]) else None
            rsi = float(row["rsi"]) if not pd.isna(row["rsi"]) else 50.0
            ema20 = float(row["ema_20"]) if not pd.isna(row["ema_20"]) else close
            ema50 = float(row["ema_50"]) if not pd.isna(row["ema_50"]) else close
            macd_hist = float(row["macd_hist"]) if not pd.isna(row["macd_hist"]) else 0.0
            adx = float(row["adx"]) if not pd.isna(row["adx"]) else 0.0

            # --- Manage open trade ---
            if open_trade is not None:
                open_trade.bars_held += 1
                # Update MFE / MAE
                if open_trade.side == "LONG":
                    fav = (high - open_trade.entry_price) / open_trade.entry_price
                    adv = (open_trade.entry_price - low) / open_trade.entry_price
                else:
                    fav = (open_trade.entry_price - low) / open_trade.entry_price
                    adv = (high - open_trade.entry_price) / open_trade.entry_price
                open_trade.mfe = max(open_trade.mfe, fav)
                open_trade.mae = max(open_trade.mae, adv)

                exit_price = None
                reason = ""

                # Conservative: if both SL and TP could be hit in same bar, assume SL first
                if open_trade.side == "LONG":
                    hit_sl = low <= open_trade.stop_loss
                    hit_tp = high >= open_trade.take_profit
                    if hit_sl and hit_tp:
                        exit_price = open_trade.stop_loss
                        reason = "SL (same-bar conflict, conservative)"
                    elif hit_sl:
                        exit_price = open_trade.stop_loss
                        reason = "SL"
                    elif hit_tp:
                        exit_price = open_trade.take_profit
                        reason = "TP"
                else:
                    hit_sl = high >= open_trade.stop_loss
                    hit_tp = low <= open_trade.take_profit
                    if hit_sl and hit_tp:
                        exit_price = open_trade.stop_loss
                        reason = "SL (same-bar conflict, conservative)"
                    elif hit_sl:
                        exit_price = open_trade.stop_loss
                        reason = "SL"
                    elif hit_tp:
                        exit_price = open_trade.take_profit
                        reason = "TP"

                if exit_price is None and open_trade.bars_held >= self.max_hold_bars:
                    exit_price = close
                    reason = "MAX_HOLD"

                if exit_price is not None:
                    # Apply slippage against the trader
                    if open_trade.side == "LONG":
                        exit_price *= (1 - self.slippage)
                    else:
                        exit_price *= (1 + self.slippage)

                    if open_trade.side == "LONG":
                        raw_pnl = (exit_price - open_trade.entry_price) * open_trade.size
                    else:
                        raw_pnl = (open_trade.entry_price - exit_price) * open_trade.size

                    fees = (open_trade.entry_price + exit_price) * open_trade.size * self.fee_rate
                    # Simple funding approx: small cost proportional to hold time
                    funding = abs(open_trade.entry_price * open_trade.size) * 0.0001 * (open_trade.bars_held / 8)

                    net_pnl = raw_pnl - fees - funding
                    open_trade.exit_time = ts
                    open_trade.exit_price = exit_price
                    open_trade.pnl = net_pnl
                    open_trade.pnl_pct = net_pnl / equity if equity else 0
                    open_trade.fees = fees
                    open_trade.funding = funding
                    open_trade.exit_reason = reason
                    trades.append(open_trade)
                    equity += net_pnl
                    open_trade = None

            # --- Generate new signal only if flat ---
            if open_trade is None and atr and atr > 0:
                # Simplified directional logic (mirrors live engine spirit)
                bullish = 0
                bearish = 0
                if close > ema20 > ema50:
                    bullish += 2
                elif close < ema20 < ema50:
                    bearish += 2
                if macd_hist > 0 and rsi > 50:
                    bullish += 1
                elif macd_hist < 0 and rsi < 50:
                    bearish += 1
                if adx >= 20:
                    if bullish > bearish:
                        bullish += 1
                    elif bearish > bullish:
                        bearish += 1

                signal = None
                if bullish >= 3 and bullish > bearish:
                    signal = "LONG"
                elif bearish >= 3 and bearish > bullish:
                    signal = "SHORT"

                if signal:
                    # Entry with slippage
                    entry = close * (1 + self.slippage) if signal == "LONG" else close * (1 - self.slippage)
                    sl_dist = atr * self.atr_sl_mult
                    tp_dist = atr * self.atr_tp_mult
                    if signal == "LONG":
                        sl = entry - sl_dist
                        tp = entry + tp_dist
                    else:
                        sl = entry + sl_dist
                        tp = entry - tp_dist

                    risk_amount = equity * self.risk_per_trade
                    size = risk_amount / sl_dist if sl_dist > 0 else 0
                    if size > 0:
                        open_trade = Trade(
                            entry_time=ts,
                            exit_time=None,
                            side=signal,
                            entry_price=entry,
                            exit_price=None,
                            stop_loss=sl,
                            take_profit=tp,
                            size=size,
                        )

            equity_curve.append(equity)
            timestamps.append(ts)

        # Close any remaining trade at last close
        if open_trade is not None:
            last = df.iloc[-1]
            exit_price = float(last["close"])
            if open_trade.side == "LONG":
                raw_pnl = (exit_price - open_trade.entry_price) * open_trade.size
            else:
                raw_pnl = (open_trade.entry_price - exit_price) * open_trade.size
            fees = (open_trade.entry_price + exit_price) * open_trade.size * self.fee_rate
            net_pnl = raw_pnl - fees
            open_trade.exit_time = last["timestamp"]
            open_trade.exit_price = exit_price
            open_trade.pnl = net_pnl
            open_trade.pnl_pct = net_pnl / equity if equity else 0
            open_trade.fees = fees
            open_trade.exit_reason = "EOD"
            trades.append(open_trade)
            equity += net_pnl
            equity_curve[-1] = equity

        result = BacktestResult(
            trades=trades,
            equity_curve=equity_curve,
            timestamps=timestamps,
            params={
                "initial_equity": self.initial_equity,
                "risk_per_trade": self.risk_per_trade,
                "fee_rate": self.fee_rate,
                "slippage": self.slippage,
                "atr_sl_mult": self.atr_sl_mult,
                "atr_tp_mult": self.atr_tp_mult,
                "max_hold_bars": self.max_hold_bars,
                "timeframe": timeframe,
                "bars": len(df),
            },
        )
        result.metrics = compute_metrics(result)
        return result


def compute_metrics(result: BacktestResult) -> Dict[str, Any]:
    """Calculate standard performance metrics from a BacktestResult."""
    trades = result.trades
    if not trades:
        return {
            "total_trades": 0,
            "net_profit": 0.0,
            "message": "No trades generated",
        }

    pnls = np.array([t.pnl for t in trades])
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    total = len(trades)
    win_rate = len(wins) / total * 100 if total else 0
    loss_rate = len(losses) / total * 100 if total else 0
    gross_profit = wins.sum() if len(wins) else 0.0
    gross_loss = abs(losses.sum()) if len(losses) else 0.0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")
    net_profit = pnls.sum()
    avg_return = pnls.mean()
    expectancy = avg_return

    # Equity / drawdown
    eq = np.array(result.equity_curve)
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / peak
    max_dd = float(dd.min()) if len(dd) else 0.0

    # Sharpe (simple, assuming each trade is a period; annualisation skipped for clarity)
    if pnls.std() > 0:
        sharpe = float(pnls.mean() / pnls.std() * np.sqrt(len(pnls)))
    else:
        sharpe = 0.0

    # Sortino
    downside = pnls[pnls < 0]
    if len(downside) and downside.std() > 0:
        sortino = float(pnls.mean() / downside.std() * np.sqrt(len(pnls)))
    else:
        sortino = 0.0

    avg_hold = np.mean([t.bars_held for t in trades]) if trades else 0

    longs = [t for t in trades if t.side == "LONG"]
    shorts = [t for t in trades if t.side == "SHORT"]

    return {
        "total_trades": total,
        "win_rate": round(win_rate, 2),
        "loss_rate": round(loss_rate, 2),
        "profit_factor": round(profit_factor, 3) if profit_factor != float("inf") else None,
        "net_profit": round(float(net_profit), 2),
        "avg_return_per_trade": round(float(avg_return), 2),
        "expectancy": round(float(expectancy), 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sharpe": round(sharpe, 3),
        "sortino": round(sortino, 3),
        "avg_holding_bars": round(float(avg_hold), 1),
        "long_trades": len(longs),
        "short_trades": len(shorts),
        "long_net": round(sum(t.pnl for t in longs), 2),
        "short_net": round(sum(t.pnl for t in shorts), 2),
        "final_equity": round(float(eq[-1]), 2) if len(eq) else result.params.get("initial_equity"),
        "total_fees": round(sum(t.fees for t in trades), 2),
        "total_funding": round(sum(t.funding for t in trades), 2),
    }
