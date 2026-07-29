"""第 6 層 — PerformanceAnalyzer：績效指標與 Buy & Hold 對比。

策略為定期定額（DCA，分批投入），因此以「金錢加權報酬率（IRR）」為主要報酬指標，
並輔以 ROI、年化、最大回撤、勝率、Sharpe。基準為「每月定額買進、永不賣出」的傻買傻抱。
所有金額為真實新台幣。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _npv(rate: float, cashflows: np.ndarray) -> float:
    t = np.arange(len(cashflows))
    with np.errstate(all="ignore"):
        return float(np.sum(cashflows / (1.0 + rate) ** t))


def irr_monthly(cashflows: np.ndarray) -> float | None:
    """月 IRR（金錢加權）。DCA 現金流有多個變號 → 掃描合理月利率區間 [-90%, +100%]，
    取所有根中「最接近 0」的經濟意義解。找不到回傳 None。"""
    cf = np.asarray(cashflows, dtype=float)
    if len(cf) < 2 or not (np.any(cf > 0) and np.any(cf < 0)):
        return None
    rates = np.arange(-0.90, 1.0001, 0.005)
    with np.errstate(all="ignore"):
        npvs = [_npv(r, cf) for r in rates]
    roots: list[float] = []
    for i in range(len(rates) - 1):
        a, b = npvs[i], npvs[i + 1]
        if a == 0.0:
            roots.append(float(rates[i]))
        elif np.isfinite(a) and np.isfinite(b) and a * b < 0:
            lo, hi, f_lo = rates[i], rates[i + 1], a
            for _ in range(80):
                mid = (lo + hi) / 2
                f_mid = _npv(mid, cf)
                if f_lo * f_mid <= 0:
                    hi = mid
                else:
                    lo, f_lo = mid, f_mid
            roots.append((lo + hi) / 2)
    return min(roots, key=abs) if roots else None


def _max_drawdown(values: np.ndarray) -> tuple[float, float]:
    """回傳 (最大回撤金額, 最大回撤比例)。以資產淨值曲線的峰谷計。"""
    if len(values) == 0:
        return 0.0, 0.0
    peak = np.maximum.accumulate(values)
    dd = values - peak
    with np.errstate(all="ignore"):
        ratio = np.where(peak > 0, dd / peak, 0.0)
    i = int(np.argmin(ratio))
    return float(dd[i]), float(ratio[i])


class PerformanceAnalyzer:
    def __init__(self, config):
        self.shares = int(config.shares_per_lot)
        self.lots = int(config.lots_per_buy)
        perf = config.performance
        self.ppy = int(perf.get("periods_per_year", 12))
        self.rf = float(perf.get("risk_free_rate", 0.0))

    def analyze(self, pdf: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
        pdf = pdf.sort_values("month").reset_index(drop=True)
        n = len(pdf)
        years = n / self.ppy

        # ── 策略 ────────────────────────────────────────────────
        strat_val = pdf["portfolio_value"].to_numpy(float)
        invested = pdf["cum_invested"].to_numpy(float)
        buy_amt = pdf["buy_amount"].to_numpy(float)
        sell_amt = pdf["sell_amount"].fillna(0).to_numpy(float)
        holdings_val = pdf["holdings_value"].to_numpy(float)

        # 現金流（投資人視角）：-投入 +賣回；期末補上未實現持倉市值
        cf = -buy_amt + sell_amt
        cf[-1] += holdings_val[-1]
        s_irr_m = irr_monthly(cf)
        s_irr_y = (1 + s_irr_m) ** self.ppy - 1 if s_irr_m is not None else None

        total_invested = float(invested[-1])
        final_value = float(strat_val[-1])
        net_profit = final_value - total_invested
        roi = net_profit / total_invested if total_invested else 0.0

        sells = pdf[pdf["pnl"].notna()]
        n_sell = int(len(sells))
        wins = int((sells["pnl"] > 0).sum())
        win_rate = wins / n_sell if n_sell else 0.0

        s_dd_amt, s_dd_ratio = _max_drawdown(strat_val)
        s_sharpe = self._sharpe(strat_val, buy_amt - sell_amt)

        strat = {
            "total_invested": round(total_invested, 0),
            "total_realized_return": round(float(pdf["cum_returned"].iloc[-1]), 0),
            "final_holdings_lots": int(pdf["holdings"].iloc[-1]),
            "final_portfolio_value": round(final_value, 0),
            "net_profit": round(net_profit, 0),
            "roi": round(roi, 4),
            "annualized_return_irr": round(s_irr_y, 4) if s_irr_y is not None else None,
            "cagr_on_value": round((final_value / total_invested) ** (1 / years) - 1, 4) if total_invested > 0 and years > 0 else None,
            "max_drawdown_amt": round(s_dd_amt, 0),
            "max_drawdown_ratio": round(s_dd_ratio, 4),
            "trades": n_sell,
            "win_rate": round(win_rate, 4),
            "sharpe": round(s_sharpe, 3) if s_sharpe is not None else None,
            "years": round(years, 2),
        }

        # ── 曲線（供視覺化）─────────────────────────────────────
        peak = np.maximum.accumulate(strat_val)
        with np.errstate(all="ignore"):
            strat_dd = np.where(peak > 0, (strat_val - peak) / peak, 0.0)
        curves = pd.DataFrame({
            "month": pdf["month"],
            "adj_open": pdf["adj_open"].round(2),
            "adj_close": pdf["adj_close"].round(2),
            "indicator": pdf["indicator"].round(2),
            "action": pdf["action"],
            "buy": pdf["buy_price"].round(2),
            "sell": pdf["sell_price"].round(2),
            "sell_pnl": pdf["pnl"].round(0),             # 該次賣出的個別損益（判斷賺賠）
            "strat_value": strat_val.round(0),
            "strat_invested": invested.round(0),
            "strat_profit": (strat_val - invested).round(0),
            "strat_drawdown_ratio": strat_dd.round(4),
            "holding_cost": pdf["cost"].round(0),        # 當前持倉成本（買入累積、賣出歸零）
            "cum_pnl": pdf["cum_pnl"].round(0),          # 已實現累積損益
        })

        # ── 每次賣出明細（以真實歷史基準：未還原價、實體張數）──────────────
        prev_ph = pdf["phys_holdings"].shift(1)   # 賣出前實體張數（歷史真實買入張數）
        prev_c = pdf["cost"].shift(1)             # 賣出前累積成本（真實 NT$）
        trades_detail = []
        for i in pdf.index[pdf["pnl"].notna()]:
            pph = float(prev_ph.iloc[i]) if pd.notna(prev_ph.iloc[i]) else 0.0
            pc = float(prev_c.iloc[i]) if pd.notna(prev_c.iloc[i]) else 0.0
            pnl = float(pdf["pnl"].iloc[i])
            trades_detail.append({
                "month": str(pdf["month"].iloc[i]),
                "lots": int(round(pph)),                                       # 實體張數（未乘 22）
                "sell_price": round(float(pdf["open_raw"].iloc[i]), 2),        # 真實賣出價（未除 22，成交於當月開盤）
                "avg_cost_price": round(pc / (pph * self.shares), 2) if pph > 0 else None,  # 真實持有成本均價
                "pnl": round(pnl, 0),                                          # 該次賣出損益 NT$
                "return_pct": round(pnl / pc, 4) if pc > 0 else None,          # 該次報酬率 = 損益 / 成本
                "months_held": int(round(pph)),                               # 持有月數（每月買1張，故=張數）
            })

        metrics = {"strategy": strat, "verdict": self._verdict(strat), "trades_detail": trades_detail}
        return metrics, curves

    def _sharpe(self, value: np.ndarray, net_flow: np.ndarray) -> float | None:
        """月報酬（簡化 Dietz：扣除當月淨投入）年化 Sharpe。僅取已投入期間。"""
        rets = []
        for t in range(1, len(value)):
            base = value[t - 1]
            if base > 0:
                rets.append((value[t] - value[t - 1] - net_flow[t]) / base)
        if len(rets) < 2:
            return None
        r = np.array(rets)
        sd = r.std(ddof=1)
        if sd == 0:
            return None
        rf_m = self.rf / self.ppy
        return float((r.mean() - rf_m) / sd * np.sqrt(self.ppy))

    @staticmethod
    def _verdict(strat: dict) -> str:
        irr = strat.get("annualized_return_irr")
        profit = strat.get("net_profit", 0)
        good = "會賺錢" if profit > 0 else "會虧損"
        irr_txt = f"年化(IRR) {irr:.2%}" if irr is not None else "年化不可得"
        return (f"策略{good}：累積淨利 {profit:,.0f} NT$、ROI {strat['roi']:.2%}、{irr_txt}；"
                f"{strat['trades']} 次賣出、勝率 {strat['win_rate']:.0%}、最大回撤 {strat['max_drawdown_ratio']:.1%}。")
