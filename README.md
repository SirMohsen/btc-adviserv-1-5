# Bitcoin Futures Quantitative Trading Adviser

**Advisory-only** Django application for BTC/USDT perpetual futures analysis.
It never places orders.

## Features (Complete Product)

### Phase 1 – Core MVP
- Multi-timeframe OHLCV (15m, 1h, 4h, 1d)
- Technical indicators (EMA, RSI, MACD, ADX, ATR, Bollinger, VWAP, RVOL)
- Funding rate, Open Interest, Long/Short ratio
- Crowding classification & squeeze risk (0–100)
- Weighted signal engine → LONG / SHORT / WAIT
- ATR-based risk management & position sizing
- Responsive Tailwind + HTMX dashboard
- Signal history & persistence

### Phase 2 – Advanced Market Analysis
- Order-book imbalance, spread, liquidity score
- Nearby liquidity clusters
- Improved multi-factor market regime detection
- Liquidity-aware signal scoring

### Phase 3 – Backtesting & Validation
- Event-driven backtester with fees, slippage, funding approximation
- Conservative same-bar SL/TP handling (no optimistic fills)
- Performance metrics: win rate, profit factor, max DD, Sharpe, Sortino, expectancy
- Walk-forward splits
- Synthetic data fallback when exchanges are unreachable
- Dashboard integration of latest backtest summary

### Phase 4 – Principles Applied
- Configurable weights and risk parameters (settings.py)
- No machine-learning complexity without validated edge
- Capital preservation bias: WAIT is first-class
- Transparent reasoning for every recommendation

## Quick Start

```bash
# Install
pip install -r requirements.txt

# Configure (optional)
export DJANGO_SECRET_KEY="change-me"
# Edit config/settings.py if you want a different SQLite path

# Migrate
python manage.py migrate

# Run server
python manage.py runserver
# → http://127.0.0.1:8000/
```

## Useful Commands

```bash
# Generate live signal
python manage.py generate_signal
python manage.py generate_signal --exchange bybit --save

# Run backtest (uses live data if available, else synthetic)
python manage.py run_backtest --save
python manage.py run_backtest --walk-forward --bars 3000

# Unit tests (pure logic, no network)
python manage.py test tests.test_risk_and_signal -v 2
```

## Architecture

```
services/
  market_data.py          # CCXT, retries, cache
  technical_analyzer.py   # Indicators + multi-TF
  derivatives_analyzer.py # Funding, OI, crowding
  squeeze_detector.py     # Long/Short squeeze risk
  liquidity_analyzer.py   # Order book & liquidity
  market_regime.py        # Regime classification
  signal_engine.py        # Weighted scoring + filters
  risk_manager.py         # Entry / SL / TP / size

backtesting/
  engine.py               # Event-driven backtester
  metrics.py              # Metrics + walk-forward helpers
  strategies.py           # Default strategy + synthetic data
```

## Important Disclaimers

- This software provides **analytical decision-support only**.
- It does **not** execute trades or place orders.
- Past backtest performance is **not** indicative of future results.
- Cryptocurrency futures trading involves substantial risk of loss.
- Always perform your own due diligence.

## Configuration

Key parameters live in `config/settings.py` under `TRADING_ADVISER`:

- Signal component weights
- ATR stop / take-profit multipliers
- Default account equity, risk per trade, max leverage, fees, slippage
- Exchange defaults and cache/timeout settings

## Data Reliability Rules

1. Never fabricates market data.
2. Uses closed-candle logic for signals.
3. Displays clear missing-data warnings.
4. Degrades to WAIT when critical inputs are unavailable.
5. Backtester avoids look-ahead bias.
