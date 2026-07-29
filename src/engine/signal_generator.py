"""第 4 層 — SignalGenerator：把「當月訊號」轉成「下一月動作」。

★ 這是避免 Look-ahead Bias 的關鍵所在，集中在單一處以便測試：
  當月(t)收盤與均線產生 signal[t]，但實際進出場在 t+1 月開盤 → action[t] = signal[t-1]。
  絕不用當月(未收盤前不可知)的資訊在當月成交。
"""
from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from src.strategy.base import Strategy


class SignalGenerator:
    def __init__(self, strategy: Strategy):
        self.strategy = strategy
        self.logs = [f"[signal] 策略={strategy.name}；action[t]=signal[t-1]（隔月開盤執行，無 look-ahead）"]

    def transform(self, sdf: DataFrame) -> DataFrame:
        sdf = self.strategy.generate_signal(sdf)
        w = Window.partitionBy("symbol").orderBy("month")
        # 動作 = 上一月訊號（True=買入意圖 / False=出清意圖 / null=無動作）
        return sdf.withColumn("action", F.lag("signal").over(w))
