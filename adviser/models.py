"""
Django models for the Bitcoin Futures Quantitative Trading Adviser.
Phase 1 models.
"""

from django.db import models
from django.utils import timezone


class UserSettings(models.Model):
    """User-configurable risk and preference settings."""

    name = models.CharField(max_length=64, default="default", unique=True)
    preferred_exchange = models.CharField(max_length=32, default="binanceusdm")
    default_timeframe = models.CharField(max_length=8, default="1h")
    account_equity = models.FloatField(default=10000.0)
    risk_per_trade = models.FloatField(default=0.01, help_text="Fraction of equity risked per trade")
    max_leverage = models.FloatField(default=10.0)
    fee_rate = models.FloatField(default=0.0004)
    slippage = models.FloatField(default=0.0005)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "User settings"

    def __str__(self):
        return f"Settings: {self.name}"


class MarketSnapshot(models.Model):
    """Point-in-time market data and analytical outputs."""

    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    exchange = models.CharField(max_length=32)
    symbol = models.CharField(max_length=32, default="BTC/USDT:USDT")

    # Price data
    mark_price = models.FloatField(null=True, blank=True)
    last_price = models.FloatField(null=True, blank=True)
    index_price = models.FloatField(null=True, blank=True)
    change_24h_pct = models.FloatField(null=True, blank=True)
    volume_24h = models.FloatField(null=True, blank=True)

    # Derivatives
    funding_rate = models.FloatField(null=True, blank=True)
    open_interest = models.FloatField(null=True, blank=True)
    long_short_ratio = models.FloatField(null=True, blank=True)
    futures_basis = models.FloatField(null=True, blank=True)

    # Analytical summary
    technical_summary = models.JSONField(default=dict, blank=True)
    derivatives_summary = models.JSONField(default=dict, blank=True)
    squeeze_summary = models.JSONField(default=dict, blank=True)
    regime = models.CharField(max_length=64, blank=True, default="")
    data_quality_notes = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["-timestamp", "exchange"]),
        ]

    def __str__(self):
        return f"Snapshot {self.exchange} @ {self.timestamp}"


class TradeSignal(models.Model):
    """Generated trading recommendation."""

    SIGNAL_CHOICES = [
        ("LONG", "Long"),
        ("SHORT", "Short"),
        ("WAIT", "Wait"),
    ]

    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    exchange = models.CharField(max_length=32)
    symbol = models.CharField(max_length=32, default="BTC/USDT:USDT")
    timeframe = models.CharField(max_length=8, default="1h")

    signal_type = models.CharField(max_length=8, choices=SIGNAL_CHOICES)
    entry_price = models.FloatField(null=True, blank=True)
    stop_loss = models.FloatField(null=True, blank=True)
    take_profit = models.FloatField(null=True, blank=True)

    bullish_score = models.FloatField(default=0.0)
    bearish_score = models.FloatField(default=0.0)
    directional_confidence = models.FloatField(default=0.0)
    trade_quality = models.FloatField(default=0.0)

    funding_rate = models.FloatField(null=True, blank=True)
    open_interest = models.FloatField(null=True, blank=True)
    long_short_ratio = models.FloatField(null=True, blank=True)
    long_squeeze_risk = models.FloatField(default=0.0)
    short_squeeze_risk = models.FloatField(default=0.0)

    market_regime = models.CharField(max_length=64, blank=True, default="")
    risk_reward_ratio = models.FloatField(null=True, blank=True)

    position_size = models.FloatField(null=True, blank=True)
    max_leverage_recommended = models.FloatField(null=True, blank=True)
    estimated_max_loss = models.FloatField(null=True, blank=True)

    analysis_notes = models.TextField(blank=True, default="")
    warnings = models.JSONField(default=list, blank=True)
    reasons_for = models.JSONField(default=list, blank=True)
    reasons_against = models.JSONField(default=list, blank=True)

    snapshot = models.ForeignKey(
        MarketSnapshot, on_delete=models.SET_NULL, null=True, blank=True, related_name="signals"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["-timestamp", "signal_type"]),
        ]

    def __str__(self):
        return f"{self.signal_type} @ {self.timestamp} ({self.exchange})"


class SignalOutcome(models.Model):
    """Post-hoc evaluation of a signal (Phase 1 basic tracking)."""

    OUTCOME_CHOICES = [
        ("WIN", "Win"),
        ("LOSS", "Loss"),
        ("BREAKEVEN", "Breakeven"),
        ("EXPIRED", "Expired / Timeout"),
        ("OPEN", "Still Open"),
        ("UNKNOWN", "Unknown"),
    ]

    signal = models.OneToOneField(TradeSignal, on_delete=models.CASCADE, related_name="outcome")
    evaluation_timestamp = models.DateTimeField(default=timezone.now)
    outcome = models.CharField(max_length=16, choices=OUTCOME_CHOICES, default="OPEN")
    realized_return = models.FloatField(null=True, blank=True)
    max_favorable_excursion = models.FloatField(null=True, blank=True)
    max_adverse_excursion = models.FloatField(null=True, blank=True)
    holding_duration_hours = models.FloatField(null=True, blank=True)
    fees = models.FloatField(null=True, blank=True)
    funding_cost = models.FloatField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")

    def __str__(self):
        return f"Outcome of {self.signal_id}: {self.outcome}"
