"""Unit tests inti AQUILA v0.1 (risk, sizing, cluster, conflict filter)."""

import unittest
import pandas as pd

from aquila.config import DEFAULT_PARAMS, PAIR_UNIVERSE
from aquila.execution.reconciliation import reconcile_positions
from aquila.market.indicators import add_core_features, kama
from aquila.portfolio.correlation import count_open_in_cluster, get_cluster
from aquila.portfolio.exposure import compute_daily_pnl_and_drawdown, compute_exposure
from aquila.risk.position_sizing import calculate_position_size, score_to_steps
from aquila.risk.risk_manager import PortfolioSnapshot, evaluate_entry_veto
from aquila.risk.stoploss_policy import compute_stop_distance_fraction
from aquila.signals.conflict_filter import resolve_signal_side
from aquila.signals.scoring import compute_scores


class TestAquilaCore(unittest.TestCase):
    def test_pair_universe_is_btc_plus_15(self):
        self.assertEqual(len(PAIR_UNIVERSE), 16)
        self.assertIn("BTC/USDT:USDT", PAIR_UNIVERSE)

    def test_stop_distance_fraction_clamped(self):
        self.assertAlmostEqual(compute_stop_distance_fraction(100, 10000), 0.022, places=4)
        self.assertEqual(compute_stop_distance_fraction(1, 10000), DEFAULT_PARAMS.min_stop_fraction)
        self.assertEqual(compute_stop_distance_fraction(5000, 10000), DEFAULT_PARAMS.max_stop_fraction)

    def test_sizing_approved_within_risk_and_margin_cap(self):
        res = calculate_position_size(
            equity=500.0,
            stop_fraction=0.015,
            score=80.0,
            min_notional=5.0,
            used_margin=0.0,
        )
        self.assertTrue(res.approved)
        self.assertLessEqual(res.leverage, 3.0)
        self.assertLessEqual(res.stake_margin, 100.0)
        # Risk budget = 500 * 0.0025 = 1.25
        self.assertAlmostEqual(res.risk_budget, 1.25, places=2)

    def test_sizing_skips_when_min_notional_exceeds_risk_cap(self):
        # Stop 5% + buffer 0.15% = 5.15% -> risk cap notional = 1.25 / 0.0515 = 24.27
        # Jika min_notional = 50 -> WAJIB REJECT (tidak boleh menaikkan risiko)
        res = calculate_position_size(
            equity=500.0,
            stop_fraction=0.05,
            score=95.0,
            min_notional=50.0,
            used_margin=0.0,
        )
        self.assertFalse(res.approved)
        self.assertIn("MIN_NOTIONAL_EXCEEDS_RISK_CAP", res.reason)

    def test_score_to_steps_bounds(self):
        self.assertEqual(score_to_steps(50.0), 0)
        self.assertEqual(score_to_steps(74.0), 0)
        self.assertEqual(score_to_steps(100.0), 200)

    def test_risk_veto_rules(self):
        ok, _ = evaluate_entry_veto(PortfolioSnapshot(2, 20.0, 500.0, 0.0, 0.0, 1, 60.0))
        self.assertTrue(ok)

        # Daily loss limit 2%
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(2, 20.0, 500.0, -0.025, 0.02, 1, 60.0))
        self.assertFalse(ok)
        self.assertIn("DAILY_LOSS_LIMIT", reason)

        # Drawdown halt 8%
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(2, 20.0, 500.0, 0.0, 0.085, 1, 60.0))
        self.assertFalse(ok)
        self.assertIn("TRADING_HALT_DRAWDOWN", reason)

        # Max open trades 10
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(10, 50.0, 500.0, 0.0, 0.0, 1, 60.0))
        self.assertFalse(ok)
        self.assertIn("MAX_OPEN_TRADES", reason)

        # Cluster limit 4
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(4, 30.0, 500.0, 0.0, 0.0, 4, 60.0))
        self.assertFalse(ok)
        self.assertIn("CLUSTER_LIMIT", reason)

        # Margin cap $100
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(3, 100.0, 500.0, 0.0, 0.0, 1, 60.0))
        self.assertFalse(ok)
        self.assertIn("MARGIN_CAP_REACHED", reason)

        # Data stale
        ok, reason = evaluate_entry_veto(PortfolioSnapshot(1, 10.0, 500.0, 0.0, 0.0, 1, 1200.0))
        self.assertFalse(ok)
        self.assertIn("DATA_STALE", reason)

    def test_cluster_counting(self):
        self.assertEqual(get_cluster("BTC/USDT:USDT"), "btc_beta_major")
        cnt = count_open_in_cluster("BTC/USDT:USDT", ["ETH/USDT:USDT", "SOL/USDT:USDT", "AVAX/USDT:USDT"])
        self.assertEqual(cnt, 2)

    def test_conflict_filter(self):
        df = pd.DataFrame({
            "score_long": [86.0, 82.0, 40.0, 65.0],
            "score_short": [40.0, 78.0, 88.0, 45.0],
        })
        sides = resolve_signal_side(df).tolist()
        self.assertEqual(sides, ["long", "no_trade", "short", "no_trade"])

    def test_exposure_computation(self):
        exp = compute_exposure([(False, 100.0), (True, 40.0), (True, 20.0)])
        self.assertAlmostEqual(exp.long_notional, 100.0)
        self.assertAlmostEqual(exp.short_notional, 60.0)
        self.assertAlmostEqual(exp.gross_exposure, 160.0)
        self.assertAlmostEqual(exp.net_exposure, 40.0)

    def test_daily_pnl_and_drawdown(self):
        # Peak = 500 + 20 = 520, current = 520 - 41.6 = 478.4 -> dd = 41.6 / 520 = 0.08
        daily_frac, dd_frac = compute_daily_pnl_and_drawdown(
            closed_pnl_abs=[20.0, -41.6],
            daily_closed_pnl_abs=[-15.0],
            reference_equity=500.0,
        )
        self.assertAlmostEqual(daily_frac, -0.03, places=4)
        self.assertAlmostEqual(dd_frac, 0.08, places=4)

    def test_reconciliation(self):
        ok_res = reconcile_positions(
            [("BTC/USDT:USDT", True), ("ETH/USDT:USDT", False)],
            [("ETH/USDT:USDT", False), ("BTC/USDT:USDT", True)],
        )
        self.assertTrue(ok_res.ok)
        bad_res = reconcile_positions(
            [("BTC/USDT:USDT", True), ("SOL/USDT:USDT", False)],
            [("BTC/USDT:USDT", False), ("ADA/USDT:USDT", True)],
        )
        self.assertFalse(bad_res.ok)
        self.assertIn("SOL/USDT:USDT", bad_res.missing_on_exchange)
        self.assertIn("ADA/USDT:USDT", bad_res.missing_locally)
        self.assertIn("BTC/USDT:USDT", bad_res.side_mismatches)

    def test_kama_and_btc_relative_strength(self):
        n = 40
        close = pd.Series([100.0 + i * 0.5 for i in range(n)])
        df = pd.DataFrame({
            "open": close - 0.1,
            "high": close + 0.3,
            "low": close - 0.3,
            "close": close,
            "volume": [1000.0] * n,
        })
        k = kama(df["close"], 10)
        self.assertFalse(pd.isna(k.iloc[-1]))
        df = add_core_features(df)
        df["roc_15m"] = 2.5
        df["btc_roc_15m"] = 0.5
        df = compute_scores(df)
        self.assertGreater(df["score_long"].iloc[-1], df["score_short"].iloc[-1])


if __name__ == "__main__":
    unittest.main()
