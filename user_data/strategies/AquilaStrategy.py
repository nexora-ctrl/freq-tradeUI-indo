"""
AquilaStrategy — Strategy Adapter tipis untuk menghubungkan Freqtrade (Execution Authority)
ke modul AQUILA (Decision, Risk & Portfolio Authority).

Sesuai AQUILA Foundation Specification v0.1:
- Single execution path melalui Freqtrade (tanpa order langsung ke Binance).
- Multi-timeframe: 1d (regime), 4h (trend), 15m (momentum), 5m (entry).
- Candle tertutup (anti look-ahead bias).
- Risk engine punya hak veto (fail-closed).
- Leverage maksimum 3x, margin isolated, stop berbasis ATR.
"""

from datetime import datetime, timezone
from typing import Optional

from pandas import DataFrame

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, informative, stoploss_from_open

from aquila.config import DEFAULT_PARAMS
from aquila.execution.reconciliation import reconcile_positions
from aquila.market.indicators import add_core_features
from aquila.market.momentum import classify_momentum
from aquila.market.regime import classify_regime
from aquila.market.trend import classify_trend
from aquila.portfolio.correlation import count_open_in_cluster, get_cluster
from aquila.portfolio.exposure import compute_daily_pnl_and_drawdown, compute_exposure
from aquila.risk.position_sizing import calculate_position_size
from aquila.risk.risk_manager import PortfolioSnapshot, evaluate_entry_veto
from aquila.risk.stoploss_policy import compute_stop_distance_fraction
from aquila.signals.candlestick import add_candlestick_flags
from aquila.signals.conflict_filter import resolve_signal_side
from aquila.signals.scoring import compute_scores
from aquila.storage.audit_log import record_audit_event


class AquilaStrategy(IStrategy):
    INTERFACE_VERSION = 3

    can_short: bool = True
    timeframe: str = "5m"
    startup_candle_count: int = 210
    process_only_new_candles: bool = True

    # Fallback stoploss keras di sisi exchange (akan diperketat oleh custom_stoploss berbasis ATR)
    stoploss: float = -0.05
    use_custom_stoploss: bool = True
    use_exit_signal: bool = True
    exit_profit_only: bool = False
    ignore_roi_if_entry_signal: bool = False

    # ROI konservatif awal (bisa diuji di backtest / OOS)
    minimal_roi = {
        "0": 0.04,
        "60": 0.025,
        "180": 0.012,
    }

    order_types = {
        "entry": "limit",
        "exit": "limit",
        "stoploss": "market",
        "stoploss_on_exchange": True,
    }

    # Proteksi cooldown & anti-chasing bawaan Freqtrade (sesuai PDF bag. 6.4 & 8.1)
    protections = [
        {
            "method": "CooldownPeriod",
            "stop_duration_candles": 6,
        },
        {
            "method": "StoplossGuard",
            "lookback_period_candles": 48,
            "trade_limit": 3,
            "stop_duration_candles": 12,
            "only_per_pair": True,
        },
    ]

    params = DEFAULT_PARAMS

    @informative("1d")
    def populate_indicators_1d(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_core_features(dataframe, self.params.atr_period)
        dataframe["regime"] = classify_regime(dataframe)
        return dataframe

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_core_features(dataframe, self.params.atr_period)
        dataframe["trend"] = classify_trend(dataframe)
        return dataframe

    @informative("15m")
    def populate_indicators_15m(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_core_features(dataframe, self.params.atr_period)
        dataframe["momentum"] = classify_momentum(dataframe)
        return dataframe

    @informative("15m", "BTC/USDT:USDT", fmt="btc_{column}_{timeframe}")
    def populate_indicators_btc_15m(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_core_features(dataframe, self.params.atr_period)
        return dataframe[["date", "open", "high", "low", "close", "volume", "roc"]]

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_core_features(dataframe, self.params.atr_period)
        dataframe = add_candlestick_flags(dataframe)
        dataframe = compute_scores(dataframe, self.params)
        dataframe["aquila_side"] = resolve_signal_side(dataframe, self.params)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        vol_ok = dataframe["vol_ratio"] >= self.params.min_volume_ratio
        no_indecision = ~dataframe["cs_indecision"]

        dataframe.loc[
            (dataframe["aquila_side"] == "long") & vol_ok & no_indecision,
            ["enter_long", "enter_tag"],
        ] = (1, "aquila_long")

        dataframe.loc[
            (dataframe["aquila_side"] == "short") & vol_ok & no_indecision,
            ["enter_short", "enter_tag"],
        ] = (1, "aquila_short")

        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Exit jika momentum 15M dan struktur 5M berbalik berlawanan
        dataframe.loc[
            (dataframe["momentum_15m"] == "bearish") & (dataframe["close"] < dataframe["ema_slow"]),
            ["exit_long", "exit_tag"],
        ] = (1, "aquila_exit_reversal")

        dataframe.loc[
            (dataframe["momentum_15m"] == "bullish") & (dataframe["close"] > dataframe["ema_slow"]),
            ["exit_short", "exit_tag"],
        ] = (1, "aquila_exit_reversal")

        return dataframe

    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> float:
        return min(self.params.max_leverage, float(max_leverage or self.params.max_leverage))

    def _is_live_audit(self) -> bool:
        try:
            return self.dp.runmode.value in ("dry_run", "live")
        except Exception:
            return False

    def _audit(self, event: dict) -> None:
        if self._is_live_audit():
            record_audit_event(self.params.audit_log_path, event)

    def _get_latest_row(self, pair: str):
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or df.empty:
            return None
        return df.iloc[-1]

    def _estimate_equity_and_margin(self):
        equity = self.params.reference_equity_usd
        try:
            if self.wallets:
                stake_cur = self.config.get("stake_currency", "USDT")
                total_w = self.wallets.get_total(stake_cur)
                if total_w and total_w > 0:
                    equity = float(total_w)
        except Exception:
            pass

        open_trades = Trade.get_open_trades()
        used_margin = sum(float(t.stake_amount or 0.0) for t in open_trades)
        return equity, used_margin, open_trades

    def _compute_live_risk_metrics(self, current_time: datetime, equity: float):
        """Menghitung daily_pnl_fraction & drawdown_fraction real-time dari histori Trade."""
        if not self._is_live_audit():
            return 0.0, 0.0
        try:
            closed = Trade.get_trades_proxy(is_open=False)
            closed_sorted = sorted(
                closed,
                key=lambda t: t.close_date_utc or t.open_date_utc or current_time,
            )
            now_utc = current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)
            today_str = now_utc.strftime("%Y-%m-%d")
            all_pnl = [float(t.close_profit_abs or 0.0) for t in closed_sorted]
            daily_pnl = [
                float(t.close_profit_abs or 0.0)
                for t in closed_sorted
                if t.close_date_utc and t.close_date_utc.strftime("%Y-%m-%d") == today_str
            ]
            # Gunakan reference equity awal untuk akumulasi drawdown agar tidak double-count
            base_eq = float(self.config.get("dry_run_wallet") or self.params.reference_equity_usd)
            daily_frac, dd_frac = compute_daily_pnl_and_drawdown(all_pnl, daily_pnl, base_eq if base_eq > 0 else equity)
            return daily_frac, dd_frac
        except Exception:
            return 0.0, 0.0

    def custom_stake_amount(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_stake: float,
        min_stake: Optional[float],
        max_stake: float,
        leverage: float,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> float:
        row = self._get_latest_row(pair)
        if row is None:
            self._audit({"pair": pair, "side": side, "decision": "REJECT", "reason": "NO_ANALYZED_DATA"})
            return 0.0

        atr_val = float(row.get("atr") or 0.0)
        stop_frac = compute_stop_distance_fraction(atr_val, current_rate, self.params)
        score = float(row.get("score_long" if side == "long" else "score_short") or 0.0)
        equity, used_margin, _ = self._estimate_equity_and_margin()

        min_notional = None
        if min_stake is not None and min_stake > 0:
            min_notional = float(min_stake) * max(1.0, float(leverage or 1.0))

        sizing = calculate_position_size(
            equity=equity,
            stop_fraction=stop_frac,
            score=score,
            min_notional=min_notional,
            used_margin=used_margin,
            max_stake_from_ft=max_stake,
            params=self.params,
        )

        self._audit(
            {
                "event": "POSITION_SIZING",
                "pair": pair,
                "side": side,
                "regime": str(row.get("regime_1d", "unknown")),
                "score": score,
                "stop_fraction": stop_frac,
                "risk_budget": sizing.risk_budget,
                "notional": sizing.notional,
                "stake_margin": sizing.stake_margin,
                "leverage": sizing.leverage,
                "decision": "APPROVE" if sizing.approved else "REJECT",
                "reason": sizing.reason,
            },
        )
        return sizing.stake_margin if sizing.approved else 0.0

    def _check_spread_ok(self, pair: str):
        """Memeriksa spread bid-ask dari orderbook saat dry_run/live."""
        if not self._is_live_audit():
            return True, "BACKTEST_SKIP"
        try:
            ob = self.dp.orderbook(pair, 1)
            bids = ob.get("bids") or []
            asks = ob.get("asks") or []
            if not bids or not asks:
                return True, "NO_ORDERBOOK_FALLBACK"
            best_bid = float(bids[0][0])
            best_ask = float(asks[0][0])
            if best_bid <= 0 or best_ask <= 0:
                return False, "INVALID_ORDERBOOK"
            mid = (best_bid + best_ask) / 2.0
            spread_pct = (best_ask - best_bid) / mid
            if spread_pct > self.params.max_spread_pct:
                return False, f"SPREAD_TOO_WIDE ({spread_pct*100:.3f}%)"
            return True, "SPREAD_OK"
        except Exception:
            return True, "ORDERBOOK_UNAVAILABLE"

    def _check_reconciliation_ok(self, open_trades):
        """Reconciliation runtime: fail-closed jika state lokal vs exchange tidak cocok."""
        if not self._is_live_audit():
            return True, "BACKTEST_SKIP"
        local_positions = [(t.pair, bool(t.is_short)) for t in open_trades]
        # Di dry_run, pastikan tidak ada duplikasi pair terbuka dengan arah konflik
        seen = {}
        for pair, is_short in local_positions:
            if pair in seen and seen[pair] != is_short:
                return False, f"LOCAL_SIDE_CONFLICT ({pair})"
            seen[pair] = is_short

        try:
            if self.dp.runmode.value == "live" and self.wallets:
                exch = getattr(self.dp, "_exchange", None)
                if exch is not None and hasattr(exch, "fetch_positions"):
                    raw_pos = exch.fetch_positions() or []
                    exch_positions = [
                        (p.get("symbol"), str(p.get("side", "")).lower() == "short")
                        for p in raw_pos
                        if float(p.get("contracts") or 0.0) > 0
                    ]
                    rec = reconcile_positions(local_positions, exch_positions)
                    return rec.ok, rec.reason
        except Exception as e:
            return False, f"RECONCILIATION_ERROR ({e})"
        return True, "RECONCILED_OK"

    def confirm_trade_entry(
        self,
        pair: str,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        current_time: datetime,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> bool:
        row = self._get_latest_row(pair)
        if row is None:
            self._audit({"event": "RISK_VETO", "pair": pair, "side": side, "decision": "REJECT", "reason": "NO_DATA"})
            return False

        equity, used_margin, open_trades = self._estimate_equity_and_margin()
        open_pairs = [t.pair for t in open_trades]
        cluster_count = count_open_in_cluster(pair, open_pairs, self.params.clusters)
        daily_pnl_frac, dd_frac = self._compute_live_risk_metrics(current_time, equity)
        exp = compute_exposure(
            (bool(t.is_short), float(t.stake_amount or 0.0) * max(1.0, float(t.leverage or 1.0)))
            for t in open_trades
        )

        candle_ts = row.get("date")
        candle_age = 0.0
        if candle_ts is not None:
            try:
                ct = candle_ts.to_pydatetime() if hasattr(candle_ts, "to_pydatetime") else candle_ts
                if ct.tzinfo is None:
                    ct = ct.replace(tzinfo=timezone.utc)
                now = current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)
                candle_age = max(0.0, (now - ct).total_seconds())
            except Exception:
                candle_age = 0.0

        snapshot = PortfolioSnapshot(
            open_trades_count=len(open_trades),
            used_margin=used_margin,
            equity=equity,
            daily_pnl_fraction=daily_pnl_frac,
            drawdown_fraction=dd_frac,
            cluster_count=cluster_count,
            candle_age_seconds=candle_age,
        )
        approved, reason = evaluate_entry_veto(snapshot, self.params)

        if approved:
            spread_ok, spread_reason = self._check_spread_ok(pair)
            if not spread_ok:
                approved, reason = False, spread_reason

        if approved:
            rec_ok, rec_reason = self._check_reconciliation_ok(open_trades)
            if not rec_ok:
                approved, reason = False, rec_reason

        self._audit(
            {
                "event": "ENTRY_CONFIRM",
                "pair": pair,
                "side": side,
                "cluster": get_cluster(pair, self.params.clusters),
                "cluster_count": cluster_count,
                "open_trades": len(open_trades),
                "used_margin": round(used_margin, 2),
                "equity": round(equity, 2),
                "gross_exposure": round(exp.gross_exposure, 2),
                "net_exposure": round(exp.net_exposure, 2),
                "daily_pnl_pct": round(daily_pnl_frac * 100.0, 2),
                "drawdown_pct": round(dd_frac * 100.0, 2),
                "decision": "APPROVE" if approved else "REJECT",
                "reason": reason,
            },
        )
        return approved

    def custom_stoploss(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        after_fill: bool,
        **kwargs,
    ) -> Optional[float]:
        # Kunci profit bertahap hanya setelah profit bermakna (tidak trailing pada noise awal)
        if current_profit >= 0.030:
            return stoploss_from_open(0.012, current_profit, is_short=trade.is_short, leverage=trade.leverage)
        if current_profit >= 0.018:
            return stoploss_from_open(0.003, current_profit, is_short=trade.is_short, leverage=trade.leverage)

        # Pertahankan stoploss awal tetap relatif terhadap harga masuk (open_rate)
        lev = max(1.0, float(trade.leverage or 1.0))
        row = self._get_latest_row(pair)
        if row is None:
            return stoploss_from_open(-self.params.min_stop_fraction * lev, current_profit, is_short=trade.is_short, leverage=lev)
        atr_val = float(row.get("atr") or 0.0)
        stop_frac = compute_stop_distance_fraction(atr_val, float(trade.open_rate or current_rate), self.params)
        if stop_frac <= 0:
            stop_frac = self.params.min_stop_fraction
        return stoploss_from_open(-stop_frac * lev, current_profit, is_short=trade.is_short, leverage=lev)

    def order_filled(
        self,
        pair: str,
        trade: Trade,
        order,
        current_time: datetime,
        **kwargs,
    ) -> None:
        self._audit(
            {
                "event": "ORDER_FILLED",
                "pair": pair,
                "trade_id": trade.id,
                "side": "short" if trade.is_short else "long",
                "amount": float(getattr(order, "filled", 0.0) or 0.0),
                "price": float(getattr(order, "average", 0.0) or getattr(order, "price", 0.0) or 0.0),
            },
        )
