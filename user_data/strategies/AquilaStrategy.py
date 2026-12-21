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
from freqtrade.strategy import IStrategy, informative

from aquila.config import DEFAULT_PARAMS
from aquila.market.indicators import add_core_features
from aquila.market.momentum import classify_momentum
from aquila.market.regime import classify_regime
from aquila.market.trend import classify_trend
from aquila.portfolio.correlation import count_open_in_cluster, get_cluster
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
            record_audit_event(
                self.params.audit_log_path,
                {"pair": pair, "side": side, "decision": "REJECT", "reason": "NO_ANALYZED_DATA"},
            )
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

        record_audit_event(
            self.params.audit_log_path,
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
            record_audit_event(
                self.params.audit_log_path,
                {"event": "RISK_VETO", "pair": pair, "side": side, "decision": "REJECT", "reason": "NO_DATA"},
            )
            return False

        equity, used_margin, open_trades = self._estimate_equity_and_margin()
        open_pairs = [t.pair for t in open_trades]
        cluster_count = count_open_in_cluster(pair, open_pairs, self.params.clusters)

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
            cluster_count=cluster_count,
            candle_age_seconds=candle_age,
        )
        approved, reason = evaluate_entry_veto(snapshot, self.params)

        record_audit_event(
            self.params.audit_log_path,
            {
                "event": "ENTRY_CONFIRM",
                "pair": pair,
                "side": side,
                "cluster": get_cluster(pair, self.params.clusters),
                "cluster_count": cluster_count,
                "open_trades": len(open_trades),
                "used_margin": round(used_margin, 2),
                "equity": round(equity, 2),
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
        row = self._get_latest_row(pair)
        if row is None:
            return None
        atr_val = float(row.get("atr") or 0.0)
        stop_frac = compute_stop_distance_fraction(atr_val, current_rate, self.params)
        if stop_frac <= 0:
            return None
        # Negatif karena Freqtrade mengharapkan rasio stoploss negatif terhadap harga saat ini
        return -stop_frac * max(1.0, float(trade.leverage or 1.0))

    def order_filled(
        self,
        pair: str,
        trade: Trade,
        order,
        current_time: datetime,
        **kwargs,
    ) -> None:
        record_audit_event(
            self.params.audit_log_path,
            {
                "event": "ORDER_FILLED",
                "pair": pair,
                "trade_id": trade.id,
                "side": "short" if trade.is_short else "long",
                "amount": float(getattr(order, "filled", 0.0) or 0.0),
                "price": float(getattr(order, "average", 0.0) or getattr(order, "price", 0.0) or 0.0),
            },
        )
