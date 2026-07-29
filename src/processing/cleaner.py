"""第 2 層 — DataCleaner：型別整理 + 分割還原（back-adjust）。

還原因子以原生欄位運算式表達（非 UDF），開盤/收盤各依自己的交易日判定，
故分割當月「開盤÷N、收盤不變」自然成立。
"""
from __future__ import annotations

from functools import reduce
from pathlib import Path

import pandas as pd
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


class DataCleaner:
    def __init__(self, config, base_dir: Path):
        self.config = config
        self.splits = self._load_splits(base_dir / config.raw["corporate_actions"], config.symbol)
        self.logs = [f"[cleaner] 分割事件 {len(self.splits)} 筆：{self.splits}"]

    @staticmethod
    def _load_splits(path: Path, symbol: str) -> list[tuple[str, float]]:
        if not path.exists():
            return []
        pdf = pd.read_csv(path)
        pdf = pdf[pdf["symbol"] == symbol]
        return [(pd.to_datetime(r["ex_date"]).strftime("%Y-%m-%d"), float(r["ratio"]))
                for _, r in pdf.iterrows()]

    def _factor_expr(self, date_col: str) -> Column:
        terms = [F.when(F.col(date_col) < F.to_date(F.lit(ex)), F.lit(ratio)).otherwise(F.lit(1.0))
                 for ex, ratio in self.splits]
        return reduce(lambda a, b: a * b, terms, F.lit(1.0))

    def transform(self, sdf: DataFrame) -> DataFrame:
        sdf = (sdf.withColumn("open_date", F.to_date("open_date"))
                  .withColumn("close_date", F.to_date("close_date"))
                  .withColumn("open_raw", F.col("open_raw").cast("double"))
                  .withColumn("close_raw", F.col("close_raw").cast("double")))
        return (sdf.withColumn("factor_open", self._factor_expr("open_date"))
                   .withColumn("factor_close", self._factor_expr("close_date"))
                   .withColumn("adj_open", F.col("open_raw") / F.col("factor_open"))
                   .withColumn("adj_close", F.col("close_raw") / F.col("factor_close")))
