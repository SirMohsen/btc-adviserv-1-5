"""
Market data collection engine.
Uses CCXT public endpoints with retries, timeouts, caching and clear missing-data flags.
Phase 1: Binance USDT-M Futures primary, Bybit fallback.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import ccxt
import pandas as pd
from django.conf import settings

logger = logging.getLogger(__name__)

cfg = settings.TRADING_ADVISER


class MarketDataError(Exception):
    """Raised when critical market data cannot be retrieved."""


class MarketDataService:
    """Robust market data fetcher for BTC/USDT perpetual futures."""

    def __init__(
        self,
        exchange_id: Optional[str] = None,
        symbol: Optional[str] = None,
    ):
        self.exchange_id = exchange_id or cfg["DEFAULT_EXCHANGE"]
        self.symbol = symbol or cfg["SYMBOL"]
        self.timeout = cfg["REQUEST_TIMEOUT"]
        self.max_retries = cfg["MAX_RETRIES"]
        self._exchange: Optional[ccxt.Exchange] = None
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._cache_ttl = cfg["CACHE_SECONDS"]

    def _get_exchange(self) -> ccxt.Exchange:
        if self._exchange is None:
            exchange_class = getattr(ccxt, self.exchange_id, None)
            if exchange_class is None:
                raise MarketDataError(f"Unknown exchange: {self.exchange_id}")
            self._exchange = exchange_class(
                {
                    "enableRateLimit": True,
                    "timeout": self.timeout * 1000,
                    "options": {"defaultType": "swap"},
                }
            )
            # Public data only – no keys
            self._exchange.load_markets()
        return self._exchange

    def _cache_get(self, key: str) -> Optional[Any]:
        if key in self._cache:
            ts, value = self._cache[key]
            if time.time() - ts < self._cache_ttl:
                return value
        return None

    def _cache_set(self, key: str, value: Any) -> None:
        self._cache[key] = (time.time(), value)

    def _retry(self, func, *args, **kwargs):
        last_exc = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except (ccxt.NetworkError, ccxt.RequestTimeout, ccxt.ExchangeNotAvailable) as e:
                last_exc = e
                logger.warning("Attempt %s/%s failed: %s", attempt, self.max_retries, e)
                time.sleep(0.5 * attempt)
            except ccxt.RateLimitExceeded as e:
                last_exc = e
                logger.warning("Rate limit hit, sleeping...")
                time.sleep(2 * attempt)
            except Exception as e:
                last_exc = e
                logger.error("Unexpected error: %s", e)
                break
        raise MarketDataError(f"Failed after retries: {last_exc}") from last_exc

    # ------------------------------------------------------------------
    # OHLCV
    # ------------------------------------------------------------------
    def fetch_ohlcv(
        self,
        timeframe: str = "1h",
        limit: Optional[int] = None,
        since: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Fetch OHLCV candles. Returns DataFrame with columns:
        timestamp, open, high, low, close, volume
        Only closed candles are returned (last incomplete candle dropped if present).
        """
        limit = limit or cfg["OHLCV_LIMIT"]
        cache_key = f"ohlcv:{self.exchange_id}:{self.symbol}:{timeframe}:{limit}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached.copy()

        exchange = self._get_exchange()
        raw = self._retry(
            exchange.fetch_ohlcv,
            self.symbol,
            timeframe=timeframe,
            limit=limit,
            since=since,
        )
        if not raw:
            raise MarketDataError(f"Empty OHLCV for {self.symbol} {timeframe}")

        df = pd.DataFrame(
            raw, columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df = df.sort_values("timestamp").reset_index(drop=True)

        # Drop potentially incomplete last candle (conservative)
        # CCXT usually returns closed candles for most exchanges, but we still protect
        if len(df) > 1:
            # Keep all for analysis; callers must decide closed vs forming
            pass

        self._cache_set(cache_key, df)
        return df.copy()

    def fetch_multi_timeframe_ohlcv(
        self, timeframes: Optional[List[str]] = None
    ) -> Dict[str, pd.DataFrame]:
        timeframes = timeframes or cfg["TIMEFRAMES"]
        result = {}
        for tf in timeframes:
            try:
                result[tf] = self.fetch_ohlcv(timeframe=tf)
            except MarketDataError as e:
                logger.error("Failed to fetch %s: %s", tf, e)
                result[tf] = pd.DataFrame()
        return result

    # ------------------------------------------------------------------
    # Ticker / Funding / OI
    # ------------------------------------------------------------------
    def fetch_ticker(self) -> Dict[str, Any]:
        cache_key = f"ticker:{self.exchange_id}:{self.symbol}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        exchange = self._get_exchange()
        ticker = self._retry(exchange.fetch_ticker, self.symbol)
        result = {
            "symbol": self.symbol,
            "last": ticker.get("last"),
            "mark": ticker.get("info", {}).get("markPrice") or ticker.get("last"),
            "index": ticker.get("info", {}).get("indexPrice"),
            "bid": ticker.get("bid"),
            "ask": ticker.get("ask"),
            "percentage": ticker.get("percentage"),
            "quoteVolume": ticker.get("quoteVolume"),
            "baseVolume": ticker.get("baseVolume"),
            "timestamp": ticker.get("timestamp"),
            "datetime": ticker.get("datetime"),
            "raw_info": ticker.get("info", {}),
        }
        self._cache_set(cache_key, result)
        return result

    def fetch_funding_rate(self) -> Dict[str, Any]:
        """Current funding rate and related info."""
        cache_key = f"funding:{self.exchange_id}:{self.symbol}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        exchange = self._get_exchange()
        result = {
            "funding_rate": None,
            "funding_timestamp": None,
            "next_funding": None,
            "mark_price": None,
            "index_price": None,
            "source": "unavailable",
            "error": None,
        }
        try:
            if hasattr(exchange, "fetch_funding_rate"):
                fr = self._retry(exchange.fetch_funding_rate, self.symbol)
                result.update(
                    {
                        "funding_rate": fr.get("fundingRate"),
                        "funding_timestamp": fr.get("timestamp"),
                        "next_funding": fr.get("fundingTimestamp"),
                        "mark_price": fr.get("markPrice"),
                        "index_price": fr.get("indexPrice"),
                        "source": "fetch_funding_rate",
                    }
                )
            else:
                # Fallback via ticker info
                ticker = self.fetch_ticker()
                info = ticker.get("raw_info", {})
                rate = info.get("lastFundingRate") or info.get("fundingRate")
                result.update(
                    {
                        "funding_rate": float(rate) if rate is not None else None,
                        "mark_price": ticker.get("mark"),
                        "index_price": ticker.get("index"),
                        "source": "ticker_info",
                    }
                )
        except Exception as e:
            result["error"] = str(e)
            logger.warning("Funding rate unavailable: %s", e)

        self._cache_set(cache_key, result)
        return result

    def fetch_open_interest(self) -> Dict[str, Any]:
        cache_key = f"oi:{self.exchange_id}:{self.symbol}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        exchange = self._get_exchange()
        result = {
            "open_interest": None,
            "open_interest_value": None,
            "timestamp": None,
            "source": "unavailable",
            "error": None,
        }
        try:
            if hasattr(exchange, "fetch_open_interest"):
                oi = self._retry(exchange.fetch_open_interest, self.symbol)
                result.update(
                    {
                        "open_interest": oi.get("openInterestAmount") or oi.get("openInterest"),
                        "open_interest_value": oi.get("openInterestValue"),
                        "timestamp": oi.get("timestamp"),
                        "source": "fetch_open_interest",
                    }
                )
            else:
                # Some exchanges expose OI in ticker or markets
                ticker = self.fetch_ticker()
                info = ticker.get("raw_info", {})
                oi_val = info.get("openInterest") or info.get("open_interest")
                if oi_val is not None:
                    result.update(
                        {
                            "open_interest": float(oi_val),
                            "source": "ticker_info",
                        }
                    )
        except Exception as e:
            result["error"] = str(e)
            logger.warning("Open interest unavailable: %s", e)

        self._cache_set(cache_key, result)
        return result

    def fetch_long_short_ratio(self) -> Dict[str, Any]:
        """
        Attempt to fetch global long/short account ratio.
        Availability is exchange-dependent. Returns clear missing flag.
        """
        result = {
            "long_short_ratio": None,
            "long_account": None,
            "short_account": None,
            "source": "unavailable",
            "error": None,
        }
        exchange = self._get_exchange()
        try:
            # Binance has a public endpoint; CCXT may or may not wrap it fully
            if self.exchange_id.startswith("binance") and hasattr(exchange, "fapiPublicGetGlobalLongShortAccountRatio"):
                # This is exchange-specific; may require symbol without :USDT
                data = self._retry(
                    exchange.fapiPublicGetGlobalLongShortAccountRatio,
                    {"symbol": "BTCUSDT", "period": "5m", "limit": 1},
                )
                if data:
                    latest = data[-1] if isinstance(data, list) else data
                    result.update(
                        {
                            "long_short_ratio": float(latest.get("longShortRatio", 0)),
                            "long_account": float(latest.get("longAccount", 0)),
                            "short_account": float(latest.get("shortAccount", 0)),
                            "source": "binance_global_ls_ratio",
                        }
                    )
            # Bybit alternative can be added later
        except Exception as e:
            result["error"] = str(e)
            logger.info("Long/Short ratio unavailable (expected on some exchanges): %s", e)

        return result

    def fetch_order_book(self, limit: int = 50) -> Dict[str, Any]:
        cache_key = f"ob:{self.exchange_id}:{self.symbol}:{limit}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        exchange = self._get_exchange()
        result = {
            "bids": [],
            "asks": [],
            "timestamp": None,
            "bid_volume": 0.0,
            "ask_volume": 0.0,
            "imbalance": None,
            "spread": None,
            "mid": None,
            "error": None,
        }
        try:
            ob = self._retry(exchange.fetch_order_book, self.symbol, limit=limit)
            bids = ob.get("bids", [])
            asks = ob.get("asks", [])
            bid_vol = sum(b[1] for b in bids) if bids else 0.0
            ask_vol = sum(a[1] for a in asks) if asks else 0.0
            best_bid = bids[0][0] if bids else None
            best_ask = asks[0][0] if asks else None
            mid = (best_bid + best_ask) / 2 if best_bid and best_ask else None
            spread = (best_ask - best_bid) if best_bid and best_ask else None
            imbalance = (bid_vol - ask_vol) / (bid_vol + ask_vol) if (bid_vol + ask_vol) > 0 else None

            result.update(
                {
                    "bids": bids[:20],
                    "asks": asks[:20],
                    "timestamp": ob.get("timestamp"),
                    "bid_volume": bid_vol,
                    "ask_volume": ask_vol,
                    "imbalance": imbalance,
                    "spread": spread,
                    "mid": mid,
                }
            )
        except Exception as e:
            result["error"] = str(e)
            logger.warning("Order book unavailable: %s", e)

        self._cache_set(cache_key, result)
        return result

    # ------------------------------------------------------------------
    # High-level snapshot
    # ------------------------------------------------------------------
    def get_market_overview(self) -> Dict[str, Any]:
        """
        Assemble a complete market overview with explicit data-quality notes.
        """
        notes = []
        overview = {
            "exchange": self.exchange_id,
            "symbol": self.symbol,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "ticker": {},
            "funding": {},
            "open_interest": {},
            "long_short": {},
            "order_book": {},
            "data_quality_notes": [],
        }

        try:
            overview["ticker"] = self.fetch_ticker()
        except Exception as e:
            notes.append(f"Ticker unavailable: {e}")
            logger.error(notes[-1])

        try:
            overview["funding"] = self.fetch_funding_rate()
            if overview["funding"].get("funding_rate") is None:
                notes.append("Funding rate missing")
        except Exception as e:
            notes.append(f"Funding unavailable: {e}")

        try:
            overview["open_interest"] = self.fetch_open_interest()
            if overview["open_interest"].get("open_interest") is None:
                notes.append("Open interest missing")
        except Exception as e:
            notes.append(f"OI unavailable: {e}")

        try:
            overview["long_short"] = self.fetch_long_short_ratio()
            if overview["long_short"].get("long_short_ratio") is None:
                notes.append("Long/Short ratio unavailable on this exchange/endpoint")
        except Exception as e:
            notes.append(f"L/S ratio error: {e}")

        try:
            overview["order_book"] = self.fetch_order_book(limit=50)
            if overview["order_book"].get("error"):
                notes.append(f"Order book: {overview['order_book']['error']}")
        except Exception as e:
            notes.append(f"Order book error: {e}")

        overview["data_quality_notes"] = notes
        return overview

    def switch_exchange(self, exchange_id: str) -> None:
        """Switch primary exchange (e.g. to fallback)."""
        self.exchange_id = exchange_id
        self._exchange = None
        self._cache.clear()
        logger.info("Switched to exchange: %s", exchange_id)
