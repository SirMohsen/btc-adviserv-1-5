"""
Risk management engine: entry, stop-loss, take-profit, position sizing.
Phase 1: ATR-based rules with configurable multipliers.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from django.conf import settings

logger = logging.getLogger(__name__)
cfg = settings.TRADING_ADVISER


class RiskManager:
    """Calculate trade parameters and position size."""

    def __init__(
        self,
        account_equity: Optional[float] = None,
        risk_per_trade: Optional[float] = None,
        max_leverage: Optional[float] = None,
        fee_rate: Optional[float] = None,
        slippage: Optional[float] = None,
    ):
        self.account_equity = account_equity or cfg["DEFAULT_ACCOUNT_EQUITY"]
        self.risk_per_trade = risk_per_trade or cfg["DEFAULT_RISK_PER_TRADE"]
        self.max_leverage = max_leverage or cfg["DEFAULT_MAX_LEVERAGE"]
        self.fee_rate = fee_rate or cfg["DEFAULT_FEE_RATE"]
        self.slippage = slippage or cfg["DEFAULT_SLIPPAGE"]
        self.sl_mult = cfg["ATR_SL_MULTIPLIER"]
        self.tp_mult = cfg["ATR_TP_MULTIPLIER"]

    def calculate(
        self,
        signal_type: str,
        entry_price: float,
        atr: float,
        regime: str = "UNCERTAIN",
    ) -> Dict[str, Any]:
        """
        Produce entry / SL / TP / size recommendation.
        signal_type: LONG | SHORT | WAIT
        """
        if signal_type == "WAIT" or entry_price is None or atr is None or atr <= 0:
            return {
                "entry_price": entry_price,
                "stop_loss": None,
                "take_profit": None,
                "position_size_units": None,
                "position_size_notional": None,
                "max_loss": None,
                "reward_risk": None,
                "recommended_leverage": None,
                "estimated_fees": None,
                "notes": ["No trade parameters for WAIT or invalid ATR/price"],
            }

        # Volatility adjustment
        vol_adj = 1.0
        if "HIGH VOLATILITY" in regime.upper():
            vol_adj = 1.3  # wider stops
        elif "LOW VOLATILITY" in regime.upper():
            vol_adj = 0.9

        sl_distance = atr * self.sl_mult * vol_adj
        tp_distance = atr * self.tp_mult * vol_adj

        if signal_type == "LONG":
            stop_loss = entry_price - sl_distance
            take_profit = entry_price + tp_distance
        else:  # SHORT
            stop_loss = entry_price + sl_distance
            take_profit = entry_price - tp_distance

        risk_amount = self.account_equity * self.risk_per_trade
        # Units that lose `risk_amount` if SL is hit (simplified, ignores fees first)
        if sl_distance <= 0:
            return {"error": "Invalid stop distance"}

        position_size_units = risk_amount / sl_distance
        notional = position_size_units * entry_price

        # Leverage required / recommended
        leverage_needed = notional / self.account_equity if self.account_equity > 0 else 0
        recommended_leverage = min(leverage_needed * 1.1, self.max_leverage)  # small buffer

        # Fees estimate (entry + exit)
        estimated_fees = notional * self.fee_rate * 2

        # Effective max loss including fees & slippage estimate
        max_loss = risk_amount + estimated_fees + (notional * self.slippage)

        rr = tp_distance / sl_distance if sl_distance > 0 else None

        notes = [
            f"SL distance = {self.sl_mult} × ATR × vol_adj({vol_adj:.2f})",
            f"TP distance = {self.tp_mult} × ATR × vol_adj({vol_adj:.2f})",
            f"Risk per trade: {self.risk_per_trade*100:.1f}% of equity",
        ]
        if recommended_leverage > self.max_leverage * 0.9:
            notes.append("Approaching max leverage limit – consider smaller size")

        return {
            "entry_price": round(entry_price, 2),
            "stop_loss": round(stop_loss, 2),
            "take_profit": round(take_profit, 2),
            "position_size_units": round(position_size_units, 6),
            "position_size_notional": round(notional, 2),
            "max_loss": round(max_loss, 2),
            "reward_risk": round(rr, 2) if rr else None,
            "recommended_leverage": round(recommended_leverage, 2),
            "estimated_fees": round(estimated_fees, 2),
            "sl_distance": round(sl_distance, 2),
            "tp_distance": round(tp_distance, 2),
            "notes": notes,
        }
