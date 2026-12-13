from django.contrib import admin
from .models import TradeSignal, MarketSnapshot, SignalOutcome, UserSettings


@admin.register(TradeSignal)
class TradeSignalAdmin(admin.ModelAdmin):
    list_display = (
        "timestamp",
        "signal_type",
        "exchange",
        "entry_price",
        "directional_confidence",
        "trade_quality",
        "long_squeeze_risk",
        "short_squeeze_risk",
        "market_regime",
    )
    list_filter = ("signal_type", "exchange", "market_regime")
    search_fields = ("analysis_notes",)
    readonly_fields = ("created_at",)


@admin.register(MarketSnapshot)
class MarketSnapshotAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "exchange", "mark_price", "funding_rate", "regime")
    list_filter = ("exchange",)


@admin.register(SignalOutcome)
class SignalOutcomeAdmin(admin.ModelAdmin):
    list_display = ("signal", "outcome", "realized_return", "evaluation_timestamp")


@admin.register(UserSettings)
class UserSettingsAdmin(admin.ModelAdmin):
    list_display = ("name", "account_equity", "risk_per_trade", "max_leverage")
