"""多檔平行示範：證明「Spark 的價值在跨檔平行」。

同一個 Spark job 內處理多檔 ETF——所有 window（均線、回測）皆 partitionBy(symbol)，
故各檔在不同分區/核心上平行運算。並示範 parquet 直讀 與 groupBy(symbol) 彙整（不收大表回 driver）。
重用單檔管線的同一批分層類別（IndicatorEngine / SignalGenerator / Backtester）→ 架構可重用性。

註：示範用真實 FinMind 資料、這些 ETF 期間無分割 → factor=1；正式多檔的分割還原
以 corporate_actions 依 symbol join（見文檔擴充路徑）。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
from pyspark.sql import functions as F

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.config import load_config                     # noqa: E402
from src.data.loader import FinMindLoader              # noqa: E402
from src.engine.backtester import Backtester          # noqa: E402
from src.engine.signal_generator import SignalGenerator  # noqa: E402
from src.processing.indicators import IndicatorEngine  # noqa: E402
from src.spark_session import get_spark                # noqa: E402
from src.strategy.ma_threshold import get_strategy     # noqa: E402

SYMBOLS = ["0050", "006208", "00631L"]                 # 大盤 / 大盤(富邦) / 2倍槓桿


def main() -> int:
    cfg = load_config(BASE)

    # ① 多檔取得（FinMind 真實資料）→ 疊成一張多 symbol 原始月K
    frames = []
    for sym in SYMBOLS:
        c = load_config(BASE)
        c.raw["symbol"] = sym
        c.raw["finmind"]["start_date"] = "2015-01-01"
        try:
            frames.append(FinMindLoader(c, BASE).load())
            print(f"[demo] 取得 {sym}")
        except Exception as exc:  # noqa: BLE001
            print(f"[demo] {sym} 取得失敗：{exc}")
    raw = pd.concat(frames, ignore_index=True)
    parquet = BASE / "data" / "multi_raw.parquet"
    raw.to_parquet(parquet, index=False)
    print(f"[demo] 多檔原始月K {len(raw)} 列（{raw['symbol'].nunique()} 檔）→ {parquet.name}")

    spark = get_spark("cfd_multi_demo")
    try:
        # ② parquet 直讀（不經 driver pandas 的擴充路徑）
        sdf = spark.read.parquet(str(parquet))
        # 這些 ETF 期間無分割 → 還原價=原始價、factor=1
        sdf = (sdf.withColumn("adj_open", F.col("open_raw"))
                  .withColumn("adj_close", F.col("close_raw"))
                  .withColumn("factor_open", F.lit(1.0)))

        # ③ 同一 job 內跑分層運算——所有 window partitionBy(symbol) → 跨檔平行
        t0 = time.time()
        sdf = IndicatorEngine(cfg).transform(sdf)
        sdf = SignalGenerator(get_strategy(cfg)).transform(sdf)
        sdf = Backtester(cfg).transform(sdf)

        # ④ groupBy(symbol) 在 Spark 內彙整，只收小結果回 driver
        summary = (sdf.groupBy("symbol").agg(
            F.count("*").alias("月數"),
            F.sum(F.when(F.col("pnl").isNotNull(), 1).otherwise(0)).alias("賣出次數"),
            F.round(F.sum(F.coalesce("pnl", F.lit(0.0))), 0).alias("已實現損益_NT$"),
            F.round(F.last("portfolio_value"), 0).alias("期末市值_NT$"),
        ).orderBy("symbol"))
        res = summary.toPandas()
        dt = time.time() - t0

        print("\n===== 多檔回測彙整（同一 Spark job，跨檔平行）=====")
        print(res.to_string(index=False))
        print(f"\n[demo] {len(SYMBOLS)} 檔於單一 Spark job 完成，運算耗時 {dt:.2f}s")
        print("[demo] 關鍵：所有 window 皆 partitionBy(symbol)，各檔於不同分區平行；"
              "檔數增加時可水平擴充（加 executor/核心），程式不變。")
    finally:
        spark.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
