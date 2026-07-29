"""回測正確性：向量化 window 結果 == 獨立 Python 迴圈參考值。"""
from src.config import load_config
from src.engine.backtester import Backtester
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _python_reference(rows, shares, lots):
    """逐月序列參考實作（動作依上一月訊號；買入還原張數 = lots × factor_open）。"""
    h = c = cum = 0.0
    out = []
    for i, r in enumerate(rows):
        prev = rows[i - 1]["signal"] if i > 0 else None
        pnl = None
        if prev is True:
            blots = lots * r["factor_open"]
            h += blots; c += r["adj_open"] * blots * shares
        elif prev is False and h > 0:
            pnl = h * shares * r["adj_open"] - c
            cum += pnl; h = 0; c = 0
        out.append((int(h), round(c, 4), round(cum, 4)))
    return out


def test_vectorized_matches_reference(spark):
    cfg = load_config(BASE)
    shares, lots = cfg.shares_per_lot, cfg.lots_per_buy
    # 合成訊號序列（含買進累積與出清）；無分割 → factor_open=1
    signals = [None, None, True, True, False, True, True, True, False, True]
    rows = [{"symbol": "X", "month": f"2020-{i+1:02d}", "adj_open": 10.0 + i, "factor_open": 1.0,
             "adj_close": 10.0 + i, "signal": s, "action": (signals[i-1] if i > 0 else None)}
            for i, s in enumerate(signals)]
    df = spark.createDataFrame(rows)
    bt = Backtester(cfg).transform(df).orderBy("month").collect()

    ref = _python_reference(rows, shares, lots)
    got = [(int(r["holdings"]), round(r["cost"], 4), round(r["cum_pnl"], 4)) for r in bt]
    assert got == ref


def test_full_pipeline_factor_aware(spark):
    """整條管線：向量化 == factor-aware Python 參考；分割前買 22 張、分割後買 1 張。"""
    from src.pipeline import Pipeline
    cfg = load_config(BASE)
    pdf, metrics, _ = Pipeline(cfg, BASE, spark=spark).run()
    pdf = pdf.sort_values("month").reset_index(drop=True)

    rows = pdf.to_dict("records")
    ref = _python_reference(rows, cfg.shares_per_lot, cfg.lots_per_buy)
    got = [(int(r["holdings"]), round(r["cost"], 4), round(r["cum_pnl"], 4)) for r in rows]
    assert got == ref                                 # 向量化 == 參考
    assert metrics["strategy"]["trades"] == 5

    # 分割前買入月 = 22 還原張；分割後 = 1 還原張
    buys = pdf[pdf["buy_lots"] > 0]
    pre = buys[buys["month"] < "2026-03"]["buy_lots"].unique()
    post = buys[buys["month"] > "2026-03"]["buy_lots"].unique()
    assert set(pre) == {22.0}
    assert set(post) == {1.0}
