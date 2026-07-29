"""均線門檻策略：當月收盤 >= 移動平均 → 該月「應持有」。"""
from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from src.strategy.base import Strategy


class MAThresholdStrategy(Strategy):
    name = "ma_threshold"

    def generate_signal(self, sdf: DataFrame) -> DataFrame:
        # 僅在指標有值（滿足視窗）時才有訊號
        return sdf.withColumn(
            "signal",
            F.when(F.col("indicator").isNotNull(), F.col("adj_close") >= F.col("indicator")),
        )


_STRATEGIES = {"ma_threshold": MAThresholdStrategy}


def get_strategy(config) -> Strategy:
    t = config.strategy["type"]
    if t not in _STRATEGIES:
        raise ValueError(f"未知策略：{t}（已註冊 {list(_STRATEGIES)}）")
    return _STRATEGIES[t]()
