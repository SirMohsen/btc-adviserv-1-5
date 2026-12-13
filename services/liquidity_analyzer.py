"""
Order-book and liquidity analysis.
Phase 2.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)


class LiquidityAnalyzer:
    """
    Analyse order-book depth, imbalance, spread and nearby liquidity.
    Visible order-book can disappear – treat as soft context only.
    """

    def __init__(self, depth_levels: int = 20):
        self.depth_levels = depth_levels

    def analyze(self, order_book: Dict[str, Any], mid_price: Optional[float] = None) -> Dict[str, Any]:
        notes = []
        result = {
            "bid_volume": 0.0,
            "ask_volume": 0.0,
            "imbalance": None,
            "spread": None,
            "spread_bps": None,
            "mid": mid_price,
            "liquidity_score": 50.0,  # 0–100, higher = better
            "near_support": None,
            "near_resistance": None,
            "depth_ratio": None,
            "warnings": [],
            "notes": notes,
        }

        if order_book.get("error") or not order_book.get("bids"):
            notes.append("Order book unavailable or empty")
            result["warnings"].append("LOW LIQUIDITY / NO ORDER BOOK")
            result["liquidity_score"] = 20.0
            return result

        bids = order_book.get("bids", [])[: self.depth_levels]
        asks = order_book.get("asks", [])[: self.depth_levels]

        bid_vol = sum(float(b[1]) for b in bids) if bids else 0.0
        ask_vol = sum(float(a[1]) for a in asks) if asks else 0.0
        best_bid = float(bids[0][0]) if bids else None
        best_ask = float(asks[0][0]) if asks else None

        mid = mid_price
        if mid is None and best_bid and best_ask:
            mid = (best_bid + best_ask) / 2

        spread = (best_ask - best_bid) if best_bid and best_ask else None
        spread_bps = (spread / mid * 10000) if spread and mid else None

        imbalance = None
        if (bid_vol + ask_vol) > 0:
            imbalance = (bid_vol - ask_vol) / (bid_vol + ask_vol)

        # Simple depth ratio (top 5 vs rest)
        top5_bid = sum(float(b[1]) for b in bids[:5]) if len(bids) >= 5 else bid_vol
        top5_ask = sum(float(a[1]) for a in asks[:5]) if len(asks) >= 5 else ask_vol
        depth_ratio = (top5_bid + top5_ask) / (bid_vol + ask_vol) if (bid_vol + ask_vol) > 0 else None

        # Liquidity score heuristics
        score = 70.0
        if spread_bps is not None:
            if spread_bps > 5:
                score -= 25
                result["warnings"].append("WIDE SPREAD")
            elif spread_bps > 2:
                score -= 10
        if bid_vol + ask_vol < 50:  # very thin for BTC
            score -= 20
            result["warnings"].append("THIN ORDER BOOK")
        if imbalance is not None and abs(imbalance) > 0.4:
            score -= 5  # strong one-sidedness can precede sweeps

        # Nearby liquidity clusters (simple volume-weighted levels)
        near_support = self._cluster_level(bids, side="bid")
        near_resistance = self._cluster_level(asks, side="ask")

        result.update(
            {
                "bid_volume": round(bid_vol, 4),
                "ask_volume": round(ask_vol, 4),
                "imbalance": round(imbalance, 4) if imbalance is not None else None,
                "spread": round(spread, 2) if spread else None,
                "spread_bps": round(spread_bps, 2) if spread_bps else None,
                "mid": mid,
                "liquidity_score": max(0.0, min(100.0, score)),
                "near_support": near_support,
                "near_resistance": near_resistance,
                "depth_ratio": round(depth_ratio, 3) if depth_ratio else None,
            }
        )
        return result

    def _cluster_level(self, levels: List, side: str = "bid") -> Optional[Dict[str, float]]:
        """Return the price level with highest size in the visible book."""
        if not levels:
            return None
        best = max(levels, key=lambda x: float(x[1]))
        return {"price": float(best[0]), "size": float(best[1]), "side": side}
