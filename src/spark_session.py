"""共用 SparkSession 建構（含效能設定）。"""
from __future__ import annotations

import os

from pyspark.sql import SparkSession


def get_spark(app_name: str = "cfd_backtest") -> SparkSession:
    os.environ.setdefault("JAVA_HOME", "/opt/homebrew/opt/openjdk@17")
    spark = (
        SparkSession.builder.appName(app_name)
        .master("local[*]")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")   # 降噪，讓計時 log 清楚
    return spark
