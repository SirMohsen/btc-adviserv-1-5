"""
Management command to generate and optionally save a trading signal.
Usage:
    python manage.py generate_signal
    python manage.py generate_signal --exchange bybit --save
"""

from django.core.management.base import BaseCommand
from adviser.views import _run_full_analysis
from adviser.models import TradeSignal, MarketSnapshot


class Command(BaseCommand):
    help = "Generate a BTC futures trading signal (advisory only)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--exchange",
            type=str,
            default="binanceusdm",
            help="Exchange id (binanceusdm, bybit, ...)",
        )
        parser.add_argument(
            "--save",
            action="store_true",
            help="Persist the signal and snapshot to the database",
        )

    def handle(self, *args, **options):
        exchange = options["exchange"]
        self.stdout.write(f"Running analysis on {exchange} ...")
        data = _run_full_analysis(exchange_id=exchange)

        if data.get("error"):
            self.stderr.write(self.style.ERROR(f"Error: {data['error']}"))
            return

        signal = data.get("signal", {})
        self.stdout.write(self.style.SUCCESS(f"Signal: {signal.get('signal_type')}"))
        self.stdout.write(f"  Bullish: {signal.get('bullish_score')}  Bearish: {signal.get('bearish_score')}")
        self.stdout.write(f"  Confidence: {signal.get('directional_confidence')}  Quality: {signal.get('trade_quality')}")
        self.stdout.write(f"  Entry: {signal.get('entry_price')}  SL: {signal.get('stop_loss')}  TP: {signal.get('take_profit')}")
        self.stdout.write(f"  Long Squeeze: {signal.get('long_squeeze_risk')}  Short Squeeze: {signal.get('short_squeeze_risk')}")
        self.stdout.write(f"  Regime: {signal.get('market_regime')}")
        if signal.get("warnings"):
            self.stdout.write(self.style.WARNING(f"  Warnings: {signal['warnings']}"))

        if options["save"]:
            overview = data["overview"]
            ticker = overview.get("ticker", {})
            snapshot = MarketSnapshot.objects.create(
                exchange=exchange,
                mark_price=ticker.get("mark"),
                last_price=ticker.get("last"),
                funding_rate=signal.get("funding_rate"),
                open_interest=signal.get("open_interest"),
                long_short_ratio=signal.get("long_short_ratio"),
                technical_summary=data.get("technical", {}),
                derivatives_summary=data.get("derivatives", {}),
                squeeze_summary=data.get("squeeze", {}),
                regime=data.get("regime", ""),
                data_quality_notes="\n".join(data.get("data_quality_notes", [])),
            )
            TradeSignal.objects.create(
                exchange=exchange,
                signal_type=signal.get("signal_type", "WAIT"),
                entry_price=signal.get("entry_price"),
                stop_loss=signal.get("stop_loss"),
                take_profit=signal.get("take_profit"),
                bullish_score=signal.get("bullish_score", 0),
                bearish_score=signal.get("bearish_score", 0),
                directional_confidence=signal.get("directional_confidence", 0),
                trade_quality=signal.get("trade_quality", 0),
                funding_rate=signal.get("funding_rate"),
                open_interest=signal.get("open_interest"),
                long_short_ratio=signal.get("long_short_ratio"),
                long_squeeze_risk=signal.get("long_squeeze_risk", 0),
                short_squeeze_risk=signal.get("short_squeeze_risk", 0),
                market_regime=signal.get("market_regime", ""),
                risk_reward_ratio=signal.get("risk_reward_ratio"),
                position_size=signal.get("position_size"),
                max_leverage_recommended=signal.get("max_leverage_recommended"),
                estimated_max_loss=signal.get("estimated_max_loss"),
                analysis_notes=signal.get("analysis_notes", ""),
                warnings=signal.get("warnings", []),
                reasons_for=signal.get("reasons_for", []),
                reasons_against=signal.get("reasons_against", []),
                snapshot=snapshot,
            )
            self.stdout.write(self.style.SUCCESS("Signal saved to database."))
