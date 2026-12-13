"""
Derivatives market positioning and crowding analysis.
Phase 1: Funding, Open Interest, basic Long/Short, crowding classification.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)


class DerivativesAnalyzer:
    """
    Analyse funding, OI, positioning and classify crowding.
    All thresholds are relative / percentile-based where possible;
    absolute fallbacks are conservative and documented.
    """

    def __init__(self):
        # Conservative absolute fallbacks (used only when history is missing)
        self.extreme_positive_funding = 0.0008  # 0.08%
        self.extreme_negative_funding = -0.0005
        self.high_positive_funding = 0.0003
        self.high_negative_funding = -0.0002

    def analyze(
        self,
        funding_data: Dict[str, Any],
        oi_data: Dict[str, Any],
        ls_data: Dict[str, Any],
        price_change_pct: Optional[float] = None,
        historical_funding: Optional[List[float]] = None,
        historical_oi: Optional[List[float]] = None,
    ) -> Dict[str, Any]:
        """
        Produce a structured derivatives summary.
        historical_* lists are optional; when present they enable percentile scoring.
        """
        notes = []
        funding_rate = funding_data.get("funding_rate")
        oi = oi_data.get("open_interest")
        ls_ratio = ls_data.get("long_short_ratio")

        # --- Funding analysis ---
        funding_z = None
        funding_percentile = None
        funding_signal = "NEUTRAL"
        if funding_rate is not None:
            if historical_funding and len(historical_funding) >= 30:
                arr = np.array(historical_funding, dtype=float)
                mean = np.nanmean(arr)
                std = np.nanstd(arr)
                if std > 0:
                    funding_z = (funding_rate - mean) / std
                funding_percentile = float(np.sum(arr < funding_rate) / len(arr) * 100)
                if funding_percentile >= 90:
                    funding_signal = "EXTREMELY_POSITIVE"
                elif funding_percentile >= 75:
                    funding_signal = "HIGH_POSITIVE"
                elif funding_percentile <= 10:
                    funding_signal = "EXTREMELY_NEGATIVE"
                elif funding_percentile <= 25:
                    funding_signal = "HIGH_NEGATIVE"
            else:
                # Absolute fallback
                if funding_rate >= self.extreme_positive_funding:
                    funding_signal = "EXTREMELY_POSITIVE"
                elif funding_rate >= self.high_positive_funding:
                    funding_signal = "HIGH_POSITIVE"
                elif funding_rate <= self.extreme_negative_funding:
                    funding_signal = "EXTREMELY_NEGATIVE"
                elif funding_rate <= self.high_negative_funding:
                    funding_signal = "HIGH_NEGATIVE"
                notes.append("Funding history limited – using absolute thresholds")
        else:
            notes.append("Funding rate missing")

        # --- Open Interest interpretation (price + OI context) ---
        oi_context = "UNKNOWN"
        if oi is not None and price_change_pct is not None:
            # Simplified directional context (caller should pass recent change)
            if price_change_pct > 0.5 and oi > 0:  # rising price (placeholder)
                oi_context = "PRICE_UP_OI_PRESENT"
            elif price_change_pct < -0.5:
                oi_context = "PRICE_DOWN_OI_PRESENT"
            # Full historical OI change analysis deferred to later enrichment
        elif oi is None:
            notes.append("Open interest missing")

        # --- Long/Short positioning ---
        ls_signal = "NEUTRAL"
        if ls_ratio is not None:
            # Typical range ~0.8–1.5; extreme > 2.0 or < 0.5
            if ls_ratio >= 2.0:
                ls_signal = "EXTREME_LONG"
            elif ls_ratio >= 1.5:
                ls_signal = "HIGH_LONG"
            elif ls_ratio <= 0.5:
                ls_signal = "EXTREME_SHORT"
            elif ls_ratio <= 0.7:
                ls_signal = "HIGH_SHORT"
        else:
            notes.append("Long/Short ratio unavailable")

        # --- Crowding classification ---
        crowding = self._classify_crowding(funding_signal, ls_signal, funding_z)

        return {
            "funding_rate": funding_rate,
            "funding_zscore": funding_z,
            "funding_percentile": funding_percentile,
            "funding_signal": funding_signal,
            "open_interest": oi,
            "oi_context": oi_context,
            "long_short_ratio": ls_ratio,
            "ls_signal": ls_signal,
            "crowding": crowding,
            "notes": notes,
            "data_complete": funding_rate is not None,  # minimum viable
        }

    def _classify_crowding(
        self,
        funding_signal: str,
        ls_signal: str,
        funding_z: Optional[float],
    ) -> str:
        """
        Hierarchical crowding classification.
        Returns one of: LOW, MODERATE, HIGH, EXTREME, UNKNOWN
        """
        extreme_flags = 0
        high_flags = 0

        if funding_signal in ("EXTREMELY_POSITIVE", "EXTREMELY_NEGATIVE"):
            extreme_flags += 1
        elif funding_signal in ("HIGH_POSITIVE", "HIGH_NEGATIVE"):
            high_flags += 1

        if ls_signal in ("EXTREME_LONG", "EXTREME_SHORT"):
            extreme_flags += 1
        elif ls_signal in ("HIGH_LONG", "HIGH_SHORT"):
            high_flags += 1

        if funding_z is not None:
            if abs(funding_z) >= 2.0:
                extreme_flags += 1
            elif abs(funding_z) >= 1.2:
                high_flags += 1

        if extreme_flags >= 1:
            return "EXTREME"
        if high_flags >= 2:
            return "HIGH"
        if high_flags >= 1:
            return "MODERATE"
        if funding_signal == "NEUTRAL" and ls_signal == "NEUTRAL":
            return "LOW"
        return "MODERATE"  # default when mixed weak signals
