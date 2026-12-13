"""
Market regime detection – Phase 2 improved.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def detect_regime(
    technical: Dict[str, Any],
    liquidity: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Returns both a primary label and supporting evidence.
    """
    primary = technical.get("primary_bias", "NEUTRAL")
    conflicting = technical.get("conflicting_timeframes", False)
    htf_score = abs(technical.get("higher_tf_score", 0.0))

    tf_1h = technical.get("timeframes", {}).get("1h", {})
    tf_4h = technical.get("timeframes", {}).get("4h", {})
    adx = tf_1h.get("adx") or tf_4h.get("adx") or 0.0
    bb_width = tf_1h.get("bb_width")
    rvol = tf_1h.get("rvol")

    evidence = []
    label = "UNCERTAIN / MIXED CONDITIONS"

    high_vol = False
    low_vol = False
    if bb_width is not None:
        if bb_width > 0.055:
            high_vol = True
            evidence.append(f"BB width elevated ({bb_width:.3f})")
        elif bb_width < 0.018:
            low_vol = True
            evidence.append(f"BB width compressed ({bb_width:.3f})")

    if high_vol:
        label = "HIGH VOLATILITY"
    elif conflicting or primary == "NEUTRAL":
        if low_vol:
            label = "SIDEWAYS / RANGE"
            evidence.append("Low volatility + no clear bias")
        else:
            label = "UNCERTAIN / MIXED CONDITIONS"
            if conflicting:
                evidence.append("Conflicting timeframes")
    elif primary == "BULLISH":
        if htf_score > 0.35 and adx >= 25:
            label = "STRONG BULLISH TREND"
            evidence.append(f"HTF bullish score {htf_score:.2f}, ADX {adx:.0f}")
        elif adx >= 18:
            label = "STRONG BULLISH TREND"
            evidence.append(f"Bullish structure, ADX {adx:.0f}")
        else:
            label = "UNCERTAIN / MIXED CONDITIONS"
            evidence.append("Bullish lean but weak ADX")
    elif primary == "BEARISH":
        if htf_score > 0.35 and adx >= 25:
            label = "STRONG BEARISH TREND"
            evidence.append(f"HTF bearish score {htf_score:.2f}, ADX {adx:.0f}")
        elif adx >= 18:
            label = "STRONG BEARISH TREND"
            evidence.append(f"Bearish structure, ADX {adx:.0f}")
        else:
            label = "UNCERTAIN / MIXED CONDITIONS"
            evidence.append("Bearish lean but weak ADX")

    if low_vol and label != "SIDEWAYS / RANGE":
        evidence.append("Low volatility environment")

    if rvol is not None and rvol > 1.8:
        evidence.append(f"High relative volume ({rvol:.2f})")

    if liquidity and liquidity.get("liquidity_score", 50) < 40:
        evidence.append("Liquidity conditions degraded")

    return {
        "label": label,
        "evidence": evidence,
        "adx": adx,
        "bb_width": bb_width,
        "high_volatility": high_vol,
        "low_volatility": low_vol,
    }
