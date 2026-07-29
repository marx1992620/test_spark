"""Orchestrator：串接七層並落地各階段。

DataLoader → DataCleaner → IndicatorEngine → Strategy/SignalGenerator
          → Backtester →(collect)→ PerformanceAnalyzer →(Visualizer 於 main)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.analytics.performance import PerformanceAnalyzer
from src.data.loader import RAW_COLUMNS, get_loader
from src.engine.backtester import Backtester
from src.engine.signal_generator import SignalGenerator
from src.processing.cleaner import DataCleaner
from src.processing.indicators import IndicatorEngine
from src.io_utils import write_csv_atomic, write_parquet_atomic
from src.spark_session import get_spark
from src.strategy.ma_threshold import get_strategy
from src.timing import Timer

# 各階段落地欄位
STAGE_COLS = {
    "00_raw": RAW_COLUMNS,
    "01_adjusted": RAW_COLUMNS + ["factor_open", "factor_close", "adj_open", "adj_close"],
    "02_indicator_signal": RAW_COLUMNS + ["adj_open", "adj_close", "indicator", "signal", "action"],
    "03_backtest": None,  # 全欄位
}


class Pipeline:
    def __init__(self, config, base_dir: Path, spark=None, timer=None):
        self.config = config
        self.base_dir = base_dir
        self.spark = spark            # 可注入（測試/共用）；None 則自建並自行關閉
        self.timer = timer or Timer()
        self.logs: list[str] = []

    def run(self) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
        cfg, base, tm = self.config, self.base_dir, self.timer

        # ① 資料取得（增量合併既有快取 + 原子寫入）
        with tm.phase("① 資料取得 Loader (增量合併 + 原子寫快取)"):
            cache = cfg.path("raw_cache")
            existing = pd.read_parquet(cache) if cache.exists() else pd.DataFrame(columns=RAW_COLUMNS)
            known = frozenset(existing["month"]) if len(existing) else frozenset()
            loader = get_loader(cfg, base)
            fetched = loader.load(known_months=known)          # TWSE 只抓缺月；其他回全量
            self.logs += loader.logs
            merged = pd.concat([existing, fetched], ignore_index=True) if len(existing) else fetched
            raw = (merged[RAW_COLUMNS].drop_duplicates("month", keep="last")
                   .sort_values("month").reset_index(drop=True))
            write_parquet_atomic(raw, cache)                   # 原子寫入，覆跑/中斷不壞檔
            self.logs.append(
                f"[pipeline] 來源={cfg.data_source}｜既有 {len(existing)} + 取得 {len(fetched)} "
                f"→ 合併 {len(raw)} 個月（新增 {len(raw) - len(existing)}），原子寫入 {cache.name}")

        # ② 建立 Spark session（注入則略過）
        owns_spark = self.spark is None
        if owns_spark:
            with tm.phase("② 建立 Spark session (JVM)"):
                spark = get_spark()
        else:
            spark = self.spark
        try:
            cleaner = DataCleaner(cfg, base)
            indicators = IndicatorEngine(cfg)
            siggen = SignalGenerator(get_strategy(cfg))
            backtester = Backtester(cfg)
            self.logs += cleaner.logs + indicators.logs + siggen.logs + backtester.logs

            # ③ pandas → Spark（eager：含首個 job 與 JVM warmup）
            with tm.phase("③ createDataFrame pandas→Spark (eager)"):
                sdf = spark.createDataFrame(raw)

            # ④ 建立轉換計畫（Spark 惰性 lazy，僅組 DAG，應很快）
            with tm.phase("④ 轉換計畫 lazy (清洗→均線→訊號→回測)"):
                sdf = cleaner.transform(sdf)
                sdf = indicators.transform(sdf)
                sdf = siggen.transform(sdf)
                sdf = backtester.transform(sdf)

            # ⑤ 觸發實際運算（action：真正的 Spark job 在此執行）
            with tm.phase("⑤ toPandas 觸發 Spark 實際運算 (action)"):
                pdf = sdf.orderBy("month").toPandas()
        finally:
            if owns_spark:
                spark.stop()

        # ⑥ 落地各階段（可用 persist_stages=false 關閉）
        if cfg.get("persist_stages", default=True):
            with tm.phase("⑥ 各階段落地 parquet+csv"):
                self.logs += self._persist_stages(pdf)
        else:
            self.logs.append("[persist] persist_stages=false，略過各階段落地")

        # ⑦ 績效分析（numpy）
        with tm.phase("⑦ 績效分析 numpy (ROI/IRR/MDD/Sharpe+B&H)"):
            metrics, curves = PerformanceAnalyzer(cfg).analyze(pdf)
        return pdf, metrics, curves

    def _persist_stages(self, pdf: pd.DataFrame) -> list[str]:
        out = self.config.path("stages_dir"); out.mkdir(parents=True, exist_ok=True)
        logs = []
        for name, cols in STAGE_COLS.items():
            sub = pdf if cols is None else pdf[[c for c in cols if c in pdf.columns]]
            write_parquet_atomic(sub, out / f"{name}.parquet")   # 原子寫入
            write_csv_atomic(sub, out / f"{name}.csv")
            logs.append(f"[persist] {name}: {len(sub.columns)} 欄 → parquet + csv（原子）")
        return logs
