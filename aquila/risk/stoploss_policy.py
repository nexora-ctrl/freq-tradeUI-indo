"""ATR Stoploss Policy sesuai keputusan baseline."""

from aquila.config import AquilaParams, DEFAULT_PARAMS


def compute_stop_distance_fraction(
    atr_value: float,
    entry_price: float,
    params: AquilaParams = DEFAULT_PARAMS,
) -> float:
    """Menghitung jarak stoploss sebagai fraksi harga (misal 0.015 = 1,5%)."""
    if entry_price <= 0 or atr_value <= 0:
        return 0.0
    raw_frac = (atr_value * params.atr_stop_multiplier) / entry_price
    return max(params.min_stop_fraction, min(params.max_stop_fraction, raw_frac))
