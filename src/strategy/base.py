"""策略抽象介面。

Strategy 只負責「由指標產生原始訊號（signal）」，不管進出場時點與部位——
時點在 SignalGenerator（隔月執行、避免 look-ahead），部位在 Backtester。
如此換策略（MA/RSI/MACD…）完全不動其它層。
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from pyspark.sql import DataFrame


class Strategy(ABC):
    name: str = "base"

    @abstractmethod
    def generate_signal(self, sdf: DataFrame) -> DataFrame:
        """在 sdf 上新增布林欄位 'signal'（該月是否「應持有」）。"""
        ...
