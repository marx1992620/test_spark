"""第 3 層 — IndicatorEngine：技術指標計算（可插拔註冊表）。

以 Spark Window 計算。新增指標（RSI/MACD…）只需註冊一個函式，
不影響其它層。目前實作 moving_average（對還原收盤的 N 月移動平均）。
"""
from __future__ import annotations

from typing import Callable

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

# 指標註冊表：name -> (df, window_size) -> Column（指標值）
_REGISTRY: dict[str, Callable[[DataFrame, int], Column]] = {}


def register(name: str):
    def deco(fn):
        _REGISTRY[name] = fn
        return fn
    return deco


@register("moving_average")
def _moving_average(sdf: DataFrame, window: int) -> Column:
    """N 個月收盤價移動平均；不足 N 筆回傳 null。"""
    w = Window.partitionBy("symbol").orderBy("month").rowsBetween(-(window - 1), 0)
    return F.when(F.count("adj_close").over(w) >= window, F.avg("adj_close").over(w))


class IndicatorEngine:
    def __init__(self, config):
        self.name = config.strategy["indicator"]
        self.window = int(config.strategy["window"])
        if self.name not in _REGISTRY:
            raise ValueError(f"未知指標：{self.name}（已註冊 {list(_REGISTRY)}）")
        self.logs = [f"[indicator] {self.name}(window={self.window}) → 欄位 'indicator'"]

    def transform(self, sdf: DataFrame) -> DataFrame:
        # 統一輸出欄名 'indicator'，供 Strategy 讀取（與指標種類解耦）
        return sdf.withColumn("indicator", _REGISTRY[self.name](sdf, self.window))
