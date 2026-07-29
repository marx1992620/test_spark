"""績效計算單元測試（純 Python，不需 Spark）。"""
import numpy as np

from src.analytics.performance import _max_drawdown, irr_monthly


def test_irr_simple():
    # -100 → 121（隔兩期）：(1+r)^2 = 1.21 → r = 10%
    assert abs(irr_monthly(np.array([-100.0, 0.0, 121.0])) - 0.10) < 1e-3


def test_irr_none_when_no_sign_change():
    assert irr_monthly(np.array([-1.0, -2.0, -3.0])) is None


def test_max_drawdown():
    amt, ratio = _max_drawdown(np.array([100.0, 120.0, 90.0, 130.0, 80.0]))
    assert abs(ratio - (80 - 130) / 130) < 1e-9   # 峰 130 → 谷 80
    assert abs(amt - (80 - 130)) < 1e-9
