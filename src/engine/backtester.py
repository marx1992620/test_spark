"""第 5 層 — Backtester：向量化回測（Spark window，無 Python 迴圈）。

部位規則：action==True → 買入「1 實體張」；action==False 且有持倉 → 全出清。
★ 還原基準下的張數修正：買「1 實體張」在分割前 = 買 factor(=22) 還原張、分割後 = 1 還原張，
  故每月還原張數 = lots × factor_open。如此金額自然為真實新台幣、跨分割一致（不需另做 ×22 事件）。
關鍵洞見：holdings 是「遇賣出歸零、遇買入+N」的遞迴 → 以「累積賣出次數」分組、組內累積和表達。
"""
from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F


class Backtester:
    def __init__(self, config):
        self.lots = int(config.lots_per_buy)
        self.shares = int(config.shares_per_lot)
        self.logs = [f"[backtest] 每次買 {self.lots} 張 × {self.shares} 股；向量化 window"]

    def transform(self, sdf: DataFrame) -> DataFrame:
        lots, shares = self.lots, self.shares
        w_ord = Window.partitionBy("symbol").orderBy("month")
        w_run = w_ord.rowsBetween(Window.unboundedPreceding, Window.currentRow)

        sdf = (sdf.withColumn("buy_flag", F.when(F.col("action") == True, 1).otherwise(0))      # noqa: E712
                  .withColumn("reset_flag", F.when(F.col("action") == False, 1).otherwise(0)))  # noqa: E712

        # 分組：累積賣出次數；每次賣出使持倉歸零、開新組
        sdf = sdf.withColumn("group_id", F.sum("reset_flag").over(w_run))
        w_grp = (Window.partitionBy("symbol", "group_id").orderBy("month")
                 .rowsBetween(Window.unboundedPreceding, Window.currentRow))

        # 當月買入還原張數 = 實體張 × 還原因子（分割前 ×22、分割後 ×1）
        buy_lots = F.col("buy_flag") * F.lit(lots) * F.col("factor_open")
        buy_amount = buy_lots * F.col("adj_open") * F.lit(shares)                    # 真實NT$ = 實體張×原始價×股數
        sdf = (sdf.withColumn("buy_lots", buy_lots)
                  # 當月真實買入張數（不乘 factor）＝歷史真實買入，對帳參考（每月 1 張）
                  .withColumn("phys_buy_lots", F.col("buy_flag") * F.lit(lots))
                  .withColumn("holdings", F.sum(buy_lots).over(w_grp))
                  # 實體張（不乘 factor）＝歷史上真實持有張數
                  .withColumn("phys_holdings", F.sum(F.col("buy_flag") * F.lit(lots)).over(w_grp))
                  .withColumn("cost", F.sum(buy_amount).over(w_grp))
                  .withColumn("buy_amount", buy_amount))

        # 賣出：action==False 且「上一列持倉>0」
        sdf = (sdf.withColumn("prev_holdings", F.lag("holdings").over(w_ord))
                  .withColumn("prev_cost", F.lag("cost").over(w_ord)))
        is_sell = (F.col("action") == False) & (F.col("prev_holdings") > 0)          # noqa: E712
        sell_amount = F.col("prev_holdings") * F.col("adj_open") * F.lit(shares)
        sdf = (sdf.withColumn("buy_price", F.when(F.col("action") == True, F.col("adj_open")))    # noqa: E712
                  .withColumn("sell_price", F.when(is_sell, F.col("adj_open")))
                  .withColumn("sell_amount", F.when(is_sell, sell_amount).otherwise(F.lit(0.0)))
                  .withColumn("pnl", F.when(is_sell, sell_amount - F.col("prev_cost"))))

        # 現金流與資產曲線（供績效分析）
        sdf = (sdf.withColumn("cum_pnl", F.sum(F.coalesce("pnl", F.lit(0.0))).over(w_run))
                  .withColumn("cum_invested", F.sum("buy_amount").over(w_run))
                  .withColumn("cum_returned", F.sum("sell_amount").over(w_run))
                  .withColumn("holdings_value", F.col("holdings") * F.col("adj_close") * F.lit(shares))
                  .withColumn("portfolio_value",
                              F.col("cum_returned") + F.col("holdings") * F.col("adj_close") * F.lit(shares)))
        return sdf.drop("prev_holdings", "prev_cost")
