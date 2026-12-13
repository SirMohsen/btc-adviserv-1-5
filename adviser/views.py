"""
Views for the Trading Adviser dashboard.
Phase 2: liquidity + improved regime.
"""

from __future__ import annotations

import logging
from django.http import JsonResponse, HttpRequest, HttpResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_GET, require_POST
from django.contrib import messages

from services.market_data import MarketDataService, MarketDataError
from services.technical_analyzer import TechnicalAnalyzer
from services.derivatives_analyzer import DerivativesAnalyzer
from services.squeeze_detector import SqueezeDetector
from services.liquidity_analyzer import LiquidityAnalyzer
from services.market_regime import detect_regime
from services.signal_engine import SignalEngine
from services.risk_manager import RiskManager

from .models import TradeSignal, MarketSnapshot

logger = logging.getLogger(__name__)


def _run_full_analysis(exchange_id: str = "binanceusdm") -> dict:
    mds = MarketDataService(exchange_id=exchange_id)
    tech = TechnicalAnalyzer()
    deriv = DerivativesAnalyzer()
    squeeze = SqueezeDetector()
    liq = LiquidityAnalyzer()
    engine = SignalEngine(RiskManager())

    notes = []
    try:
        overview = mds.get_market_overview()
    except MarketDataError as e:
        logger.error("Market data failure: %s", e)
        return {"error": str(e), "data_quality_notes": [str(e)]}

    try:
        ohlcv = mds.fetch_multi_timeframe_ohlcv()
    except Exception as e:
        notes.append(f"OHLCV error: {e}")
        ohlcv = {}

    technical = tech.multi_timeframe_analysis(ohlcv)

    mid = overview.get("ticker", {}).get("mark") or overview.get("ticker", {}).get("last")
    liquidity = liq.analyze(overview.get("order_book", {}), mid_price=mid)

    regime_info = detect_regime(technical, liquidity)
    regime_label = regime_info.get("label", "UNCERTAIN / MIXED CONDITIONS")

    pct = overview.get("ticker", {}).get("percentage")
    derivatives = deriv.analyze(
        funding_data=overview.get("funding", {}),
        oi_data=overview.get("open_interest", {}),
        ls_data=overview.get("long_short", {}),
        price_change_pct=pct,
    )

    squeeze_result = squeeze.assess(
        derivatives=derivatives,
        technical=technical,
        funding_rate=derivatives.get("funding_rate"),
    )

    signal = engine.generate(
        technical=technical,
        derivatives=derivatives,
        squeeze=squeeze_result,
        market_overview=overview,
        regime=regime_info,
        liquidity=liquidity,
    )

    return {
        "overview": overview,
        "technical": technical,
        "derivatives": derivatives,
        "squeeze": squeeze_result,
        "liquidity": liquidity,
        "regime": regime_label,
        "regime_info": regime_info,
        "signal": signal,
        "data_quality_notes": overview.get("data_quality_notes", []) + notes,
        "retrieved_at": overview.get("retrieved_at"),
        "exchange": exchange_id,
    }


@require_GET
def dashboard(request: HttpRequest) -> HttpResponse:
    exchange = request.GET.get("exchange", "binanceusdm")
    context = _run_full_analysis(exchange_id=exchange)

    recent_signals = TradeSignal.objects.all()[:10]
    total = TradeSignal.objects.exclude(signal_type="WAIT").count()
    wins = TradeSignal.objects.filter(outcome__outcome="WIN").count()
    win_rate = (wins / total * 100) if total > 0 else None

    try:
        from backtesting.metrics import load_latest_backtest_summary
        backtest_summary = load_latest_backtest_summary()
    except Exception:
        backtest_summary = None

    context.update(
        {
            "recent_signals": recent_signals,
            "stats": {
                "total_directional": total,
                "wins": wins,
                "win_rate": round(win_rate, 1) if win_rate is not None else None,
            },
            "backtest": backtest_summary,
        }
    )
    return render(request, "adviser/dashboard.html", context)


@require_GET
def api_refresh(request: HttpRequest) -> JsonResponse:
    exchange = request.GET.get("exchange", "binanceusdm")
    data = _run_full_analysis(exchange_id=exchange)
    signal = data.get("signal", {})
    return JsonResponse(
        {
            "signal_type": signal.get("signal_type"),
            "bullish_score": signal.get("bullish_score"),
            "bearish_score": signal.get("bearish_score"),
            "directional_confidence": signal.get("directional_confidence"),
            "trade_quality": signal.get("trade_quality"),
            "entry_price": signal.get("entry_price"),
            "stop_loss": signal.get("stop_loss"),
            "take_profit": signal.get("take_profit"),
            "long_squeeze_risk": signal.get("long_squeeze_risk"),
            "short_squeeze_risk": signal.get("short_squeeze_risk"),
            "regime": data.get("regime"),
            "warnings": signal.get("warnings", []),
            "retrieved_at": data.get("retrieved_at"),
            "error": data.get("error"),
        }
    )


@require_POST
def save_signal(request: HttpRequest) -> HttpResponse:
    exchange = request.POST.get("exchange", "binanceusdm")
    data = _run_full_analysis(exchange_id=exchange)

    if data.get("error"):
        messages.error(request, f"Cannot save: {data['error']}")
        return redirect("adviser:dashboard")

    overview = data["overview"]
    signal = data["signal"]
    ticker = overview.get("ticker", {})

    snapshot = MarketSnapshot.objects.create(
        exchange=exchange,
        mark_price=ticker.get("mark"),
        last_price=ticker.get("last"),
        index_price=ticker.get("index"),
        change_24h_pct=ticker.get("percentage"),
        volume_24h=ticker.get("quoteVolume"),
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

    messages.success(request, "Signal saved successfully.")
    return redirect("adviser:dashboard")
