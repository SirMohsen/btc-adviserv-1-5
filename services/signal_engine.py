"""
Signal generation engine.
Phase 2: Incorporates liquidity analysis and improved regime handling.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Union

from django.conf import settings

from services.risk_manager import RiskManager

logger = logging.getLogger(__name__)
cfg = settings.TRADING_ADVISER
WEIGHTS = cfg["WEIGHTS"]


class SignalEngine:
    """Generate advisory signals with explicit reasoning."""

    def __init__(self, risk_manager: Optional[RiskManager] = None):
        self.risk_manager = risk_manager or RiskManager()

    def generate(
        self,
        technical: Dict[str, Any],
        derivatives: Dict[str, Any],
        squeeze: Dict[str, Any],
        market_overview: Dict[str, Any],
        regime: Union[str, Dict[str, Any]] = "UNCERTAIN / MIXED CONDITIONS",
        liquidity: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        warnings: List[str] = list(squeeze.get("warnings", []))
        reasons_for: List[str] = []
        reasons_against: List[str] = []

        # Normalise regime
        if isinstance(regime, dict):
            regime_label = regime.get("label", "UNCERTAIN / MIXED CONDITIONS")
            regime_evidence = regime.get("evidence", [])
        else:
            regime_label = str(regime)
            regime_evidence = []

        bullish = 0.0
        bearish = 0.0

        # 1. Higher-timeframe trend (25%)
        primary = technical.get("primary_bias", "NEUTRAL")
        htf_score = technical.get("higher_tf_score", 0.0)
        if primary == "BULLISH":
            bullish += WEIGHTS["higher_tf_trend"] * 100 * min(1.0, abs(htf_score) * 2)
            reasons_for.append(f"Higher-TF bias BULLISH (score {htf_score:.2f})")
        elif primary == "BEARISH":
            bearish += WEIGHTS["higher_tf_trend"] * 100 * min(1.0, abs(htf_score) * 2)
            reasons_for.append(f"Higher-TF bias BEARISH (score {htf_score:.2f})")
        else:
            reasons_against.append("No clear higher-timeframe bias")

        if technical.get("conflicting_timeframes"):
            warnings.append("CONFLICTING TIMEFRAMES")
            bullish *= 0.7
            bearish *= 0.7
            reasons_against.append("Timeframe conflict – confidence reduced")

        # 2. Momentum (15%)
        tf_1h = technical.get("timeframes", {}).get("1h", {})
        mom = tf_1h.get("momentum", "NEUTRAL")
        if mom == "BULLISH":
            bullish += WEIGHTS["momentum"] * 80
            reasons_for.append("1H momentum bullish")
        elif mom == "BEARISH":
            bearish += WEIGHTS["momentum"] * 80
            reasons_for.append("1H momentum bearish")

        rsi = tf_1h.get("rsi")
        if rsi is not None:
            if rsi > 70:
                bullish *= 0.85
                reasons_against.append(f"RSI overbought ({rsi:.1f})")
            elif rsi < 30:
                bearish *= 0.85
                reasons_against.append(f"RSI oversold ({rsi:.1f})")

        # 3. Volume / VWAP (15%)
        rvol = tf_1h.get("rvol")
        price_vs_vwap = tf_1h.get("price_vs_vwap", "UNKNOWN")
        if rvol is not None and rvol > 1.3:
            if primary == "BULLISH":
                bullish += WEIGHTS["volume_vwap"] * 60
                reasons_for.append(f"Elevated relative volume ({rvol:.2f})")
            elif primary == "BEARISH":
                bearish += WEIGHTS["volume_vwap"] * 60
                reasons_for.append(f"Elevated relative volume ({rvol:.2f})")
        if price_vs_vwap == "ABOVE" and primary == "BULLISH":
            bullish += WEIGHTS["volume_vwap"] * 30
        elif price_vs_vwap == "BELOW" and primary == "BEARISH":
            bearish += WEIGHTS["volume_vwap"] * 30

        # 4. Derivatives (20%)
        funding_signal = derivatives.get("funding_signal", "NEUTRAL")
        crowding = derivatives.get("crowding", "UNKNOWN")
        if funding_signal in ("EXTREMELY_POSITIVE", "HIGH_POSITIVE"):
            bearish += WEIGHTS["derivatives"] * 30
            reasons_against.append(f"Crowded long funding: {funding_signal}")
        elif funding_signal in ("EXTREMELY_NEGATIVE", "HIGH_NEGATIVE"):
            bullish += WEIGHTS["derivatives"] * 30
            reasons_against.append(f"Crowded short funding: {funding_signal}")

        if crowding in ("HIGH", "EXTREME"):
            bullish *= 0.85
            bearish *= 0.85
            reasons_against.append(f"Derivatives crowding: {crowding}")

        # 5. Order-book / liquidity (15%)
        if liquidity:
            imb = liquidity.get("imbalance")
            liq_score = liquidity.get("liquidity_score", 50)
            if imb is not None:
                if imb > 0.2:
                    bullish += WEIGHTS["orderbook_liquidity"] * 40
                    reasons_for.append(f"Order-book imbalance favors bids ({imb:.2f})")
                elif imb < -0.2:
                    bearish += WEIGHTS["orderbook_liquidity"] * 40
                    reasons_for.append(f"Order-book imbalance favors asks ({imb:.2f})")
            if liq_score < 40:
                bullish *= 0.8
                bearish *= 0.8
                warnings.append("LOW LIQUIDITY")
                reasons_against.append(f"Liquidity score low ({liq_score:.0f})")
            for w in liquidity.get("warnings", []):
                if w not in warnings:
                    warnings.append(w)
        else:
            # fallback to overview order book
            ob = market_overview.get("order_book", {})
            imbalance = ob.get("imbalance")
            if imbalance is not None:
                if imbalance > 0.2:
                    bullish += WEIGHTS["orderbook_liquidity"] * 40
                elif imbalance < -0.2:
                    bearish += WEIGHTS["orderbook_liquidity"] * 40

        # 6. Volatility / regime (10%)
        if "HIGH VOLATILITY" in regime_label.upper():
            bullish *= 0.8
            bearish *= 0.8
            warnings.append("HIGH VOLATILITY")
            reasons_against.append("High volatility regime – size down")
        elif "STRONG BULLISH" in regime_label.upper():
            bullish += WEIGHTS["volatility_regime"] * 70
        elif "STRONG BEARISH" in regime_label.upper():
            bearish += WEIGHTS["volatility_regime"] * 70
        elif "SIDEWAYS" in regime_label.upper() or "RANGE" in regime_label.upper():
            bullish *= 0.7
            bearish *= 0.7
            reasons_against.append("Sideways / range regime")
        elif "UNCERTAIN" in regime_label.upper() or "MIXED" in regime_label.upper():
            bullish *= 0.6
            bearish *= 0.6
            reasons_against.append("Uncertain market regime")

        bullish = min(100.0, max(0.0, bullish))
        bearish = min(100.0, max(0.0, bearish))

        # Hard filters
        long_sq = squeeze.get("long_squeeze_risk", 0)
        short_sq = squeeze.get("short_squeeze_risk", 0)

        signal_type = "WAIT"
        if bullish >= 55 and bullish > bearish + 10 and long_sq < 55:
            signal_type = "LONG"
        elif bearish >= 55 and bearish > bullish + 10 and short_sq < 55:
            signal_type = "SHORT"
        else:
            if long_sq >= 55 and bullish > bearish:
                warnings.append("LONG WITH HIGH SQUEEZE RISK")
                reasons_against.append(f"Long squeeze risk too high ({long_sq})")
            if short_sq >= 55 and bearish > bullish:
                warnings.append("SHORT WITH HIGH SQUEEZE RISK")
                reasons_against.append(f"Short squeeze risk too high ({short_sq})")
            if bullish < 45 and bearish < 45:
                reasons_against.append("Directional evidence insufficient")
            if not derivatives.get("data_complete", True):
                warnings.append("INSUFFICIENT DATA")
                reasons_against.append("Critical derivatives data missing")

        directional_confidence = max(bullish, bearish)
        if signal_type == "WAIT":
            directional_confidence = min(directional_confidence, 40)

        trade_quality = directional_confidence
        if long_sq > 40 or short_sq > 40:
            trade_quality *= 0.85
        if "HIGH VOLATILITY" in warnings:
            trade_quality *= 0.9
        if technical.get("conflicting_timeframes"):
            trade_quality *= 0.85
        if liquidity and liquidity.get("liquidity_score", 50) < 40:
            trade_quality *= 0.85
        trade_quality = min(100.0, max(0.0, trade_quality))

        ticker = market_overview.get("ticker", {})
        entry = ticker.get("mark") or ticker.get("last")
        atr = tf_1h.get("atr")

        risk_params = self.risk_manager.calculate(
            signal_type=signal_type,
            entry_price=entry,
            atr=atr,
            regime=regime_label,
        )

        analysis_notes = (
            f"Bullish {bullish:.1f} | Bearish {bearish:.1f} | "
            f"Regime: {regime_label} | Crowding: {crowding}"
        )

        return {
            "signal_type": signal_type,
            "bullish_score": round(bullish, 1),
            "bearish_score": round(bearish, 1),
            "directional_confidence": round(directional_confidence, 1),
            "trade_quality": round(trade_quality, 1),
            "entry_price": risk_params.get("entry_price"),
            "stop_loss": risk_params.get("stop_loss"),
            "take_profit": risk_params.get("take_profit"),
            "position_size": risk_params.get("position_size_units"),
            "position_notional": risk_params.get("position_size_notional"),
            "max_leverage_recommended": risk_params.get("recommended_leverage"),
            "estimated_max_loss": risk_params.get("max_loss"),
            "risk_reward_ratio": risk_params.get("reward_risk"),
            "long_squeeze_risk": long_sq,
            "short_squeeze_risk": short_sq,
            "market_regime": regime_label,
            "regime_evidence": regime_evidence,
            "funding_rate": derivatives.get("funding_rate"),
            "open_interest": derivatives.get("open_interest"),
            "long_short_ratio": derivatives.get("long_short_ratio"),
            "warnings": list(set(warnings)),
            "reasons_for": reasons_for,
            "reasons_against": reasons_against,
            "analysis_notes": analysis_notes,
            "risk_notes": risk_params.get("notes", []),
            "liquidity_score": liquidity.get("liquidity_score") if liquidity else None,
        }
