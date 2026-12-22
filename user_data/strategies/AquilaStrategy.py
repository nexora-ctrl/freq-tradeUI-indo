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
import math
from typing import Optional
from zoneinfo import ZoneInfo

from pandas import DataFrame

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, informative, stoploss_from_open

from aquila.config import DEFAULT_PARAMS
from aquila.execution.reconciliation import reconcile_positions, reconciliation_unavailable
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

    # Batas stoploss statis exchange = -(max_stop_fraction * max_leverage) = -0.15 (-15% margin).
    # Di Freqtrade futures, custom_stoploss TIDAK bisa memperlebar stoploss statis.
    # Nilai -0.15 memastikan stop ATR dinamis (hingga 5% jarak harga x 3x leverage) tidak terpotong
    # terlalu cepat, sementara risiko modal per trade tetap dibatasi 0,25% equity oleh sizing.
    stoploss: float = -(DEFAULT_PARAMS.max_stop_fraction * DEFAULT_PARAMS.max_leverage)
    use_custom_stoploss: bool = True
    use_exit_signal: bool = True
    exit_profit_only: bool = False
    ignore_roi_if_entry_signal: bool = False

    # ROI awal dalam satuan rasio profit terhadap MARGIN/STAKE (sudah dikalikan leverage).
    # Pada leverage 3x: 0.04 = +4% margin (~1,33% gerak harga underlying).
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

    def _compute_live_risk_metrics(self, current_time: datetime, equity: float, open_trades):
        """
        Menghitung daily_pnl_fraction & drawdown_fraction real-time dengan batas hari Asia/Jakarta (WIB).
        Mengembalikan (status, daily_pnl_fraction, drawdown_fraction, detail).
        status:
          - "VALID": data histori & unrealized PnL berhasil dihitung.
          - "INVALID": parameter/data tidak valid (fail-closed).
          - "UNKNOWN": gagal membaca histori atau harga posisi terbuka (fail-closed).

        Catatan biaya/funding:
        - Closed trades (`close_profit_abs`) di Freqtrade futures sudah memasukkan fee & funding fee.
        - Open trades (`calc_profit`) memperkirakan unrealized PnL terhadap rate pasar terbaru.
        """
        if not self._is_live_audit():
            return "VALID", 0.0, 0.0, "BACKTEST_MODE"
        try:
            if equity <= 0 or not math.isfinite(equity):
                return "INVALID", 0.0, 0.0, "INVALID_EQUITY"

            wib_tz = ZoneInfo("Asia/Jakarta")
            now_utc = current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)
            today_wib = now_utc.astimezone(wib_tz).strftime("%Y-%m-%d")

            closed = Trade.get_trades_proxy(is_open=False)
            closed_sorted = sorted(
                closed,
                key=lambda t: t.close_date_utc or t.open_date_utc or now_utc,
            )
            all_pnl = [float(t.close_profit_abs or 0.0) for t in closed_sorted]
            daily_pnl = []
            for t in closed_sorted:
                if t.close_date_utc:
                    c_dt = t.close_date_utc if t.close_date_utc.tzinfo else t.close_date_utc.replace(tzinfo=timezone.utc)
                    if c_dt.astimezone(wib_tz).strftime("%Y-%m-%d") == today_wib:
                        daily_pnl.append(float(t.close_profit_abs or 0.0))

            # Tambahkan unrealized PnL dari posisi terbuka agar daily loss & drawdown tidak buta floating loss
            unrealized_pnl = 0.0
            for t in open_trades:
                rate = None
                try:
                    tkr = self.dp.ticker(t.pair)
                    if isinstance(tkr, dict):
                        last_p = float(tkr.get("last") or 0.0)
                        if last_p > 0 and math.isfinite(last_p):
                            rate = last_p
                except Exception:
                    rate = None
                if rate is None:
                    row_t = self._get_latest_row(t.pair)
                    if row_t is not None:
                        close_p = float(row_t.get("close") or 0.0)
                        if close_p > 0 and math.isfinite(close_p):
                            rate = close_p
                if rate is None:
                    return "UNKNOWN", 0.0, 0.0, f"UNREALIZED_RATE_MISSING ({t.pair})"
                if hasattr(t, "calc_profit"):
                    unrealized_pnl += float(t.calc_profit(rate) or 0.0)
                else:
                    # Fallback aman jika object mock tanpa calc_profit
                    open_r = float(getattr(t, "open_rate", 0.0) or 0.0)
                    amt = float(getattr(t, "amount", 0.0) or 0.0)
                    if open_r > 0 and amt > 0:
                        diff = (open_r - rate) if t.is_short else (rate - open_r)
                        unrealized_pnl += diff * amt

            base_eq = float(self.config.get("dry_run_wallet") or self.params.reference_equity_usd)
            ref_eq = base_eq if base_eq > 0 else equity
            all_with_unrealized = list(all_pnl) + ([unrealized_pnl] if open_trades else [])
            daily_with_unrealized = list(daily_pnl) + ([unrealized_pnl] if open_trades else [])
            daily_frac, dd_frac = compute_daily_pnl_and_drawdown(all_with_unrealized, daily_with_unrealized, ref_eq)
            if not (math.isfinite(daily_frac) and math.isfinite(dd_frac)):
                return "INVALID", 0.0, 0.0, "NON_FINITE_RISK_METRICS"
            return "VALID", daily_frac, dd_frac, "OK"
        except Exception as e:
            return "UNKNOWN", 0.0, 0.0, f"RISK_METRICS_ERROR ({e})"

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
        # FAIL-CLOSED MUTLAK: Freqtrade dapat fallback ke proposed_stake jika exception tidak tertangkap.
        try:
            row = self._get_latest_row(pair)
            if row is None:
                self._audit({"event": "POSITION_SIZING", "pair": pair, "side": side, "decision": "REJECT", "reason": "NO_ANALYZED_DATA"})
                return 0.0

            if not current_rate or current_rate <= 0 or not math.isfinite(float(current_rate)):
                self._audit({"event": "POSITION_SIZING", "pair": pair, "side": side, "decision": "REJECT", "reason": "INVALID_CURRENT_RATE"})
                return 0.0

            atr_val = float(row.get("atr") or 0.0)
            if atr_val <= 0 or not math.isfinite(atr_val):
                self._audit({"event": "POSITION_SIZING", "pair": pair, "side": side, "decision": "REJECT", "reason": "INVALID_ATR"})
                return 0.0

            stop_frac = compute_stop_distance_fraction(atr_val, float(current_rate), self.params)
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
        except Exception as e:
            self._audit(
                {
                    "event": "POSITION_SIZING",
                    "pair": pair,
                    "side": side,
                    "decision": "REJECT",
                    "reason": f"SIZING_EXCEPTION ({e})",
                },
            )
            return 0.0

    def _check_spread_ok(self, pair: str):
        """Memeriksa spread bid-ask dari orderbook saat dry_run/live (fail-closed)."""
        if not self._is_live_audit():
            return True, "BACKTEST_SKIP"
        try:
            ob = self.dp.orderbook(pair, 1)
            if not isinstance(ob, dict):
                return False, "INVALID_ORDERBOOK_FORMAT"
            bids = ob.get("bids") or []
            asks = ob.get("asks") or []
            if not bids or not asks:
                return False, "ORDERBOOK_EMPTY"
            best_bid = float(bids[0][0])
            best_ask = float(asks[0][0])
            if not (math.isfinite(best_bid) and math.isfinite(best_ask)):
                return False, "INVALID_ORDERBOOK_VALUES"
            if best_bid <= 0 or best_ask <= 0 or best_ask < best_bid:
                return False, "INVALID_ORDERBOOK"
            mid = (best_bid + best_ask) / 2.0
            spread_pct = (best_ask - best_bid) / mid
            if spread_pct > self.params.max_spread_pct:
                return False, f"SPREAD_TOO_WIDE ({spread_pct*100:.3f}%)"
            return True, "SPREAD_OK"
        except Exception as e:
            return False, f"ORDERBOOK_UNAVAILABLE ({e})"

    def _check_reconciliation_ok(self, open_trades):
        """
        Reconciliation runtime (fail-closed).
        Membedakan status MATCHED, MISMATCHED, dan UNAVAILABLE; dua status terakhir memblokir entry.
        Catatan: pada mode `live`, Freqtrade IStrategy belum mengekspos `fetch_positions()` publik,
        sehingga adapter ini memeriksa `self.dp._exchange` secara aman dan fail-closed jika tidak tersedia.
        """
        if not self._is_live_audit():
            return True, "MATCHED", "BACKTEST_SKIP"
        local_positions = [(t.pair, bool(t.is_short)) for t in open_trades]
        seen = {}
        for pair, is_short in local_positions:
            if pair in seen and seen[pair] != is_short:
                return False, "MISMATCHED", f"LOCAL_SIDE_CONFLICT ({pair})"
            seen[pair] = is_short

        if self.dp.runmode.value == "live":
            try:
                exch = getattr(self.dp, "_exchange", None)
                if exch is None or not hasattr(exch, "fetch_positions"):
                    res = reconciliation_unavailable("EXCHANGE_FETCH_POSITIONS_MISSING")
                    return res.ok, res.status, res.reason
                raw_pos = exch.fetch_positions()
                if raw_pos is None or not isinstance(raw_pos, (list, tuple)):
                    res = reconciliation_unavailable("EXCHANGE_POSITIONS_INVALID_RESPONSE")
                    return res.ok, res.status, res.reason
                exch_positions = [
                    (p.get("symbol"), str(p.get("side", "")).lower() == "short")
                    for p in raw_pos
                    if isinstance(p, dict) and float(p.get("contracts") or 0.0) > 0
                ]
                rec = reconcile_positions(local_positions, exch_positions)
                return rec.ok, rec.status, rec.reason
            except Exception as e:
                res = reconciliation_unavailable(str(e))
                return res.ok, res.status, res.reason
        return True, "MATCHED", "DRY_RUN_LOCAL_OK"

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
        try:
            row = self._get_latest_row(pair)
            if row is None:
                self._audit({"event": "RISK_VETO", "pair": pair, "side": side, "decision": "REJECT", "reason": "NO_DATA"})
                return False

            equity, used_margin, open_trades = self._estimate_equity_and_margin()
            open_pairs = [t.pair for t in open_trades]
            cluster_count = count_open_in_cluster(pair, open_pairs, self.params.clusters)
            risk_status, daily_pnl_frac, dd_frac, risk_detail = self._compute_live_risk_metrics(
                current_time, equity, open_trades
            )

            # Hitung eksposur aktif & proyeksi setelah entry baru
            exp = compute_exposure(
                (bool(t.is_short), float(t.stake_amount or 0.0) * max(1.0, float(t.leverage or 1.0)))
                for t in open_trades
            )
            incoming_is_short = str(side).lower() == "short"
            incoming_notional = max(0.0, float(amount or 0.0) * float(rate or 0.0))
            projected_exp = compute_exposure(
                [(bool(t.is_short), float(t.stake_amount or 0.0) * max(1.0, float(t.leverage or 1.0))) for t in open_trades]
                + [(incoming_is_short, incoming_notional)]
            )

            # Estimasi open risk total portofolio (konservatif: risk_per_trade x (jumlah posisi terbuka + 1))
            estimated_open_risk = (len(open_trades) + 1) * (equity * self.params.risk_per_trade)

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
                    candle_age = float(self.params.max_candle_age_seconds + 1)

            snapshot = PortfolioSnapshot(
                open_trades_count=len(open_trades),
                used_margin=used_margin,
                equity=equity,
                daily_pnl_fraction=daily_pnl_frac,
                drawdown_fraction=dd_frac,
                cluster_count=cluster_count,
                candle_age_seconds=candle_age,
                risk_state_status=risk_status,
                gross_exposure=exp.gross_exposure,
                net_exposure=exp.net_exposure,
                projected_gross_exposure=projected_exp.gross_exposure,
                projected_net_exposure=projected_exp.net_exposure,
                estimated_open_risk=estimated_open_risk,
            )
            approved, reason = evaluate_entry_veto(snapshot, self.params)

            if approved:
                spread_ok, spread_reason = self._check_spread_ok(pair)
                if not spread_ok:
                    approved, reason = False, spread_reason

            rec_status = "SKIPPED"
            if approved:
                rec_ok, rec_status, rec_reason = self._check_reconciliation_ok(open_trades)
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
                    "risk_state_status": risk_status,
                    "risk_state_detail": risk_detail,
                    "reconciliation_status": rec_status,
                    "gross_exposure": round(exp.gross_exposure, 2),
                    "net_exposure": round(exp.net_exposure, 2),
                    "projected_gross_exposure": round(projected_exp.gross_exposure, 2),
                    "projected_net_exposure": round(projected_exp.net_exposure, 2),
                    "estimated_open_risk": round(estimated_open_risk, 2),
                    "daily_pnl_pct": round(daily_pnl_frac * 100.0, 2),
                    "drawdown_pct": round(dd_frac * 100.0, 2),
                    "decision": "APPROVE" if approved else "REJECT",
                    "reason": reason,
                },
            )
            return approved
        except Exception as e:
            self._audit(
                {
                    "event": "ENTRY_CONFIRM",
                    "pair": pair,
                    "side": side,
                    "decision": "REJECT",
                    "reason": f"CONFIRM_ENTRY_EXCEPTION ({e})",
                },
            )
            return False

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
        # Catatan satuan Freqtrade Futures:
        # `current_profit` dan argumen pertama `stoploss_from_open()` adalah rasio profit
        # terhadap MARGIN/STAKE (sudah memperhitungkan leverage).
        # Pada leverage 3x: +1.8% margin (~0.60% harga) -> kunci +0.3% margin (~0.10% harga).
        #                  +3.0% margin (~1.00% harga) -> kunci +1.2% margin (~0.40% harga).
        lev = max(1.0, float(trade.leverage or 1.0))
        try:
            if current_profit >= 0.030:
                return stoploss_from_open(0.012, current_profit, is_short=trade.is_short, leverage=lev)
            if current_profit >= 0.018:
                return stoploss_from_open(0.003, current_profit, is_short=trade.is_short, leverage=lev)

            # Pertahankan stoploss awal berbasis ATR relatif terhadap harga masuk (open_rate)
            row = self._get_latest_row(pair)
            if row is None:
                return stoploss_from_open(-self.params.min_stop_fraction * lev, current_profit, is_short=trade.is_short, leverage=lev)
            atr_val = float(row.get("atr") or 0.0)
            stop_frac = compute_stop_distance_fraction(atr_val, float(trade.open_rate or current_rate), self.params)
            if stop_frac <= 0 or not math.isfinite(stop_frac):
                stop_frac = self.params.min_stop_fraction
            return stoploss_from_open(-stop_frac * lev, current_profit, is_short=trade.is_short, leverage=lev)
        except Exception:
            return stoploss_from_open(-self.params.min_stop_fraction * lev, current_profit, is_short=trade.is_short, leverage=lev)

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
