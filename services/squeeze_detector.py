"""
Long / Short squeeze risk assessment (0–100 scores).
Phase 1: Rule-based, transparent scoring. Not a prediction of certainty.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class SqueezeDetector:
    """
    Compute independent Long Squeeze Risk and Short Squeeze Risk scores.
    High score = elevated risk of a squeeze against that side.
    """

    def assess(
        self,
        derivatives: Dict[str, Any],
        technical: Dict[str, Any],
        funding_rate: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Returns:
            long_squeeze_risk: 0-100
            short_squeeze_risk: 0-100
            warnings: list of strings
            explanation: dict
        """
        long_risk = 0.0
        short_risk = 0.0
        warnings = []
        explanation = {"long": [], "short": []}

        funding_signal = derivatives.get("funding_signal", "NEUTRAL")
        ls_signal = derivatives.get("ls_signal", "NEUTRAL")
        crowding = derivatives.get("crowding", "UNKNOWN")
        funding_z = derivatives.get("funding_zscore")
        primary_bias = technical.get("primary_bias", "NEUTRAL")
        conflicting = technical.get("conflicting_timeframes", False)

        # ---------- Long Squeeze Risk (longs crowded → potential cascade down) ----------
        # Extremely positive funding
        if funding_signal == "EXTREMELY_POSITIVE":
            long_risk += 35
            explanation["long"].append("Extremely positive funding (+35)")
        elif funding_signal == "HIGH_POSITIVE":
            long_risk += 20
            explanation["long"].append("High positive funding (+20)")

        # Long positioning
        if ls_signal == "EXTREME_LONG":
            long_risk += 25
            explanation["long"].append("Extreme long positioning (+25)")
        elif ls_signal == "HIGH_LONG":
            long_risk += 15
            explanation["long"].append("High long positioning (+15)")

        # Crowding
        if crowding == "EXTREME":
            long_risk += 15
            explanation["long"].append("Extreme crowding classification (+15)")
        elif crowding == "HIGH":
            long_risk += 10
            explanation["long"].append("High crowding (+10)")

        # Momentum weakening while funding high (early warning)
        tf_1h = technical.get("timeframes", {}).get("1h", {})
        if tf_1h.get("momentum") == "BEARISH" and funding_signal in (
            "HIGH_POSITIVE",
            "EXTREMELY_POSITIVE",
        ):
            long_risk += 10
            explanation["long"].append("Weakening momentum with positive funding (+10)")

        # ---------- Short Squeeze Risk ----------
        if funding_signal == "EXTREMELY_NEGATIVE":
            short_risk += 35
            explanation["short"].append("Extremely negative funding (+35)")
        elif funding_signal == "HIGH_NEGATIVE":
            short_risk += 20
            explanation["short"].append("High negative funding (+20)")

        if ls_signal == "EXTREME_SHORT":
            short_risk += 25
            explanation["short"].append("Extreme short positioning (+25)")
        elif ls_signal == "HIGH_SHORT":
            short_risk += 15
            explanation["short"].append("High short positioning (+15)")

        if crowding == "EXTREME":
            short_risk += 15
            explanation["short"].append("Extreme crowding classification (+15)")
        elif crowding == "HIGH":
            short_risk += 10
            explanation["short"].append("High crowding (+10)")

        tf_1h = technical.get("timeframes", {}).get("1h", {})
        if tf_1h.get("momentum") == "BULLISH" and funding_signal in (
            "HIGH_NEGATIVE",
            "EXTREMELY_NEGATIVE",
        ):
            short_risk += 10
            explanation["short"].append("Improving momentum with negative funding (+10)")

        # Cap at 100
        long_risk = min(100.0, max(0.0, long_risk))
        short_risk = min(100.0, max(0.0, short_risk))

        # Warnings
        if long_risk >= 60:
            warnings.append("POTENTIAL LONG SQUEEZE")
            warnings.append("HIGH LONG CROWDING")
        elif long_risk >= 40:
            warnings.append("ELEVATED LONG SQUEEZE RISK")

        if short_risk >= 60:
            warnings.append("POTENTIAL SHORT SQUEEZE")
            warnings.append("HIGH SHORT CROWDING")
        elif short_risk >= 40:
            warnings.append("ELEVATED SHORT SQUEEZE RISK")

        if derivatives.get("data_complete") is False:
            warnings.append("INSUFFICIENT DERIVATIVES DATA")

        return {
            "long_squeeze_risk": round(long_risk, 1),
            "short_squeeze_risk": round(short_risk, 1),
            "warnings": warnings,
            "explanation": explanation,
            "crowding": crowding,
        }
