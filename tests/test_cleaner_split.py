"""分割還原：跨分割當月「開盤(分割前)÷N、收盤(分割後)不變」，依交易日判定。"""
from pathlib import Path

from src.config import load_config
from src.processing.cleaner import DataCleaner

BASE = Path(__file__).resolve().parent.parent


def test_intramonth_split_adjustment(spark):
    cfg = load_config(BASE)                       # 內含 2026-03-15 1拆22
    cleaner = DataCleaner(cfg, BASE)
    data = [
        ("00631L", "2026-02", "2026-02-01", "2026-02-26", 434.0, 537.85),  # 全在分割前
        ("00631L", "2026-03", "2026-03-01", "2026-03-31", 516.55, 19.26),  # 開盤前、收盤後
        ("00631L", "2026-04", "2026-04-01", "2026-04-30", 20.64, 28.61),   # 全在分割後
    ]
    cols = ["symbol", "month", "open_date", "close_date", "open_raw", "close_raw"]
    out = {r["month"]: r for r in cleaner.transform(spark.createDataFrame(data, cols)).collect()}

    assert out["2026-02"]["factor_open"] == 22.0 and out["2026-02"]["factor_close"] == 22.0
    assert out["2026-03"]["factor_open"] == 22.0 and out["2026-03"]["factor_close"] == 1.0
    assert out["2026-04"]["factor_open"] == 1.0 and out["2026-04"]["factor_close"] == 1.0
    assert abs(out["2026-03"]["adj_open"] - 516.55 / 22) < 1e-6
    assert abs(out["2026-03"]["adj_close"] - 19.26) < 1e-6
