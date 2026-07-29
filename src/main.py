"""管線入口：資料取得 → Spark 七層 → 各階段落地 → 績效分析 → 最終 CSV / JSON / 儀表板。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from src.config import load_config          # noqa: E402
from src.io_utils import write_csv_atomic, write_text_atomic  # noqa: E402
from src.pipeline import Pipeline           # noqa: E402
from src.timing import Timer                # noqa: E402
from src.viz.dashboard import build_dashboard  # noqa: E402

FINAL_COLUMNS = [
    ("month", "月份"), ("open_raw", "月K開盤價(原始)"), ("adj_open", "還原開盤價"),
    ("close_raw", "月K收盤價(原始)"), ("adj_close", "還原收盤價"),
    ("indicator", "12月移動平均(還原)"), ("signal", "收盤>=均線"),
    ("buy_price", "買入價"),
    ("phys_buy_lots", "當月買入張數(真實)"), ("buy_lots", "當月買入張數(還原)"),
    ("holdings", "持有張數(還原)"), ("cost", "成本(NT$)"),
    ("sell_price", "賣出價"), ("pnl", "損益(NT$)"), ("cum_pnl", "累積損益(NT$)"),
]
ROUND2 = ["open_raw", "adj_open", "close_raw", "adj_close", "indicator", "buy_price", "sell_price"]
ROUND0 = ["cost", "pnl", "cum_pnl"]


def format_final(pdf: pd.DataFrame) -> pd.DataFrame:
    out = pdf.copy()
    for c in ROUND2:
        out[c] = out[c].round(2)
    for c in ROUND0:
        out[c] = out[c].round(0)
    out["holdings"] = out["holdings"].fillna(0).astype(int)
    out["buy_lots"] = out["buy_lots"].fillna(0).astype(int)
    out["phys_buy_lots"] = out["phys_buy_lots"].fillna(0).astype(int)
    return out[[c for c, _ in FINAL_COLUMNS]].rename(columns=dict(FINAL_COLUMNS))


def main() -> int:
    cfg = load_config(BASE_DIR)
    timer = Timer()
    print("===== 開始執行（各環節耗時）=====", flush=True)
    pipeline = Pipeline(cfg, BASE_DIR, timer=timer)
    pdf, metrics, curves = pipeline.run()

    # ⑧ 最終格式化 CSV（原子發布）
    with timer.phase("⑧ 格式化＋寫最終 CSV"):
        write_csv_atomic(format_final(pdf), cfg.path("output_csv"))
    # ⑨ 績效 JSON（原子發布）
    with timer.phase("⑨ 寫 performance.json"):
        write_text_atomic(cfg.path("metrics_json"), json.dumps(metrics, ensure_ascii=False, indent=2))
    # ⑩ 互動儀表板
    with timer.phase("⑩ 產生互動儀表板 HTML"):
        build_dashboard(curves, metrics, cfg, cfg.path("dashboard_html"))

    timer.summary()

    s = metrics["strategy"]
    print("\n===== 執行摘要 =====")
    for line in pipeline.logs:
        print(line)
    print(f"[main] 月份筆數：{len(pdf)}（{pdf['month'].iloc[0]} ~ {pdf['month'].iloc[-1]}）")
    print(f"[main] 交易次數：{s['trades']}｜勝率：{s['win_rate']:.0%}")
    print(f"[main] 總投入：{s['total_invested']:,.0f}｜期末市值：{s['final_portfolio_value']:,.0f}｜累積淨利：{s['net_profit']:,.0f}")
    print(f"[main] 總報酬率 ROI：{s['roi']:.2%}｜年化(IRR)：{fmt_pct(s['annualized_return_irr'])}｜最大回撤：{s['max_drawdown_ratio']:.2%}")
    print(f"[main] 結論：{metrics['verdict']}")
    print(f"[main] 輸出：{cfg.path('output_csv').name} / {cfg.path('metrics_json').name} / {cfg.path('dashboard_html').name}")
    return 0


def fmt_pct(v):
    return "—" if v is None else f"{v:.2%}"


if __name__ == "__main__":
    raise SystemExit(main())
