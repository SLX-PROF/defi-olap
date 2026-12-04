from datetime import date
import pytest
from deploy.pipeline import normalize_history


def test_daily_history_keeps_latest_point_in_utc():
    rows = normalize_history([
        {'date': 1735779600, 'totalLiquidityUSD': 200},
        {'date': 1735776000, 'totalLiquidityUSD': 100},
    ], 42)
    assert len(rows) == 1
    assert rows[0] == (date(2025, 1, 2), 42, 0, 1, 200, 1, 1)


def test_history_rejects_nonfinite_values():
    with pytest.raises(ValueError):
        normalize_history([{'date': 1735776000, 'totalLiquidityUSD': float('nan')}], 42)
