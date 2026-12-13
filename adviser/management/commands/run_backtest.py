"""
Run historical backtest of the adviser strategy.
Falls back to synthetic data when live exchange data is unavailable.

Usage:
    python manage.py run_backtest
    python manage.py run_backtest --bars 3000 --save
"""

from django.core.management.base import BaseCommand
import pandas as pd

from backtesting.strategies import run_default_strategy, generate_synthetic_ohlcv
from backtesting.metrics import save_backtest_summary, walk_forward_splits
from backtesting.engine import BacktestEngine
from services.market_data import MarketDataService, MarketDataError


class Command(BaseCommand):
    help = "Run backtest of the BTC futures strategy (advisory validation)"

    def add_arguments(self, parser):
        parser.add_argument("--bars", type=int, default=2000, help="Number of synthetic bars if needed")
        parser.add_argument("--timeframe", type=str, default="1h")
        parser.add_argument("--save", action="store_true", help="Persist summary for dashboard")
        parser.add_argument("--walk-forward", action="store_true", help="Run simple walk-forward")
        parser.add_argument("--exchange", type=str, default="binanceusdm")

    def handle(self, *args, **options):
        tf = options["timeframe"]
        df = None

        # Try live historical data first
        self.stdout.write("Attempting to fetch historical OHLCV ...")
        try:
            mds = MarketDataService(exchange_id=options["exchange"])
            df = mds.fetch_ohlcv(timeframe=tf, limit=min(options["bars"], 1500))
            if df is None or len(df) < 100:
                raise MarketDataError("Insufficient bars returned")
            self.stdout.write(self.style.SUCCESS(f"Fetched {len(df)} live bars from {options['exchange']}"))
        except Exception as e:
            self.stdout.write(self.style.WARNING(f"Live data unavailable ({e}). Using synthetic data."))
            df = generate_synthetic_ohlcv(n_bars=options["bars"])
            self.stdout.write(f"Generated {len(df)} synthetic bars")

        if options["walk_forward"]:
            self._run_walk_forward(df, tf)
        else:
            result = run_default_strategy(df, timeframe=tf)
            self._print_metrics(result.metrics)
            if options["save"]:
                save_backtest_summary(result)
                self.stdout.write(self.style.SUCCESS("Summary saved for dashboard."))

    def _print_metrics(self, m):
        self.stdout.write("--- Backtest Metrics ---")
        for k, v in m.items():
            self.stdout.write(f"  {k}: {v}")

    def _run_walk_forward(self, df, tf):
        splits = walk_forward_splits(len(df), train_ratio=0.65, n_splits=3)
        self.stdout.write(f"Walk-forward splits: {len(splits)}")
        all_metrics = []
        for i, (train_end, test_start, test_end) in enumerate(splits):
            test_df = df.iloc[test_start:test_end].reset_index(drop=True)
            if len(test_df) < 80:
                continue
            # Warm-up: include some prior bars for indicators
            warm = max(0, test_start - 80)
            full = df.iloc[warm:test_end].reset_index(drop=True)
            engine = BacktestEngine()
            # Only evaluate trades whose entry is inside the test window
            result = engine.run(full, timeframe=tf)
            # Filter trades to test period
            test_start_ts = df.iloc[test_start]["timestamp"]
            test_trades = [t for t in result.trades if t.entry_time >= test_start_ts]
            result.trades = test_trades
            from backtesting.engine import compute_metrics
            result.metrics = compute_metrics(result)
            self.stdout.write(f"\nSplit {i+1} (bars {test_start}-{test_end}):")
            self._print_metrics(result.metrics)
            all_metrics.append(result.metrics)

        if all_metrics:
            avg_wr = sum(m.get("win_rate", 0) for m in all_metrics) / len(all_metrics)
            avg_pf = sum(m.get("profit_factor") or 0 for m in all_metrics) / len(all_metrics)
            self.stdout.write(self.style.SUCCESS(
                f"\nWalk-forward avg win rate: {avg_wr:.1f}% | avg profit factor: {avg_pf:.2f}"
            ))
