"""
Unit tests for risk manager and signal scoring (no network required).
"""

import os
import django
from django.test import SimpleTestCase

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from services.risk_manager import RiskManager
from services.squeeze_detector import SqueezeDetector
from services.derivatives_analyzer import DerivativesAnalyzer
from services.market_regime import detect_regime


class RiskManagerTests(SimpleTestCase):
    def test_long_rr_ratio(self):
        rm = RiskManager(account_equity=10000, risk_per_trade=0.01)
        result = rm.calculate("LONG", entry_price=50000, atr=500, regime="STRONG BULLISH TREND")
        self.assertIsNotNone(result["stop_loss"])
        self.assertIsNotNone(result["take_profit"])
        self.assertLess(result["stop_loss"], 50000)
        self.assertGreater(result["take_profit"], 50000)
        self.assertAlmostEqual(result["reward_risk"], 2.0, places=1)

    def test_wait_returns_none_levels(self):
        rm = RiskManager()
        result = rm.calculate("WAIT", entry_price=50000, atr=500)
        self.assertIsNone(result["stop_loss"])
        self.assertIsNone(result["take_profit"])

    def test_high_vol_widens_stops(self):
        rm = RiskManager()
        normal = rm.calculate("LONG", 50000, 500, "STRONG BULLISH TREND")
        highvol = rm.calculate("LONG", 50000, 500, "HIGH VOLATILITY")
        self.assertGreater(highvol["sl_distance"], normal["sl_distance"])


class SqueezeDetectorTests(SimpleTestCase):
    def test_extreme_positive_funding_raises_long_risk(self):
        det = SqueezeDetector()
        deriv = {
            "funding_signal": "EXTREMELY_POSITIVE",
            "ls_signal": "EXTREME_LONG",
            "crowding": "EXTREME",
            "data_complete": True,
        }
        tech = {"primary_bias": "BULLISH", "timeframes": {"1h": {"momentum": "BEARISH"}}}
        result = det.assess(deriv, tech)
        self.assertGreaterEqual(result["long_squeeze_risk"], 60)
        self.assertIn("POTENTIAL LONG SQUEEZE", result["warnings"])

    def test_neutral_low_risk(self):
        det = SqueezeDetector()
        deriv = {
            "funding_signal": "NEUTRAL",
            "ls_signal": "NEUTRAL",
            "crowding": "LOW",
            "data_complete": True,
        }
        tech = {"primary_bias": "NEUTRAL", "timeframes": {}}
        result = det.assess(deriv, tech)
        self.assertEqual(result["long_squeeze_risk"], 0)
        self.assertEqual(result["short_squeeze_risk"], 0)


class DerivativesAnalyzerTests(SimpleTestCase):
    def test_extreme_funding_classification(self):
        da = DerivativesAnalyzer()
        result = da.analyze(
            funding_data={"funding_rate": 0.001},
            oi_data={"open_interest": 100000},
            ls_data={"long_short_ratio": 2.5},
        )
        self.assertEqual(result["funding_signal"], "EXTREMELY_POSITIVE")
        self.assertIn(result["crowding"], ("HIGH", "EXTREME"))


class RegimeTests(SimpleTestCase):
    def test_uncertain_on_conflict(self):
        tech = {
            "primary_bias": "NEUTRAL",
            "conflicting_timeframes": True,
            "higher_tf_score": 0.1,
            "timeframes": {"1h": {"adx": 15, "bb_width": 0.03}},
        }
        regime = detect_regime(tech)
        self.assertIsInstance(regime, dict)
        self.assertIn(regime["label"], ("UNCERTAIN / MIXED CONDITIONS", "SIDEWAYS / RANGE"))
