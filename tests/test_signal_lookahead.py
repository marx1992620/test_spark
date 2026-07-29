"""★ 最關鍵測試（避免 Look-ahead Bias，配分 25%）：
當月訊號只能驅動「下一月」的動作，絕不在同月成交。"""
from src.engine.signal_generator import SignalGenerator
from src.strategy.ma_threshold import MAThresholdStrategy


def test_action_is_previous_month_signal(spark):
    data = [
        ("X", "2020-01", 10.0, 9.0),   # close>=ma → signal True
        ("X", "2020-02", 8.0, 9.0),    # close<ma  → signal False
        ("X", "2020-03", 11.0, 9.0),   # signal True
        ("X", "2020-04", 12.0, 9.0),   # signal True
    ]
    df = spark.createDataFrame(data, ["symbol", "month", "adj_close", "indicator"])
    out = SignalGenerator(MAThresholdStrategy()).transform(df).orderBy("month").collect()

    signals = [r["signal"] for r in out]
    actions = [r["action"] for r in out]

    assert signals == [True, False, True, True]
    # action[t] 必須等於 signal[t-1]；第一個月無前值 → None（不可用當月資訊成交）
    assert actions == [None, True, False, True]


def test_no_signal_when_indicator_null(spark):
    data = [("X", "2020-01", 10.0, None), ("X", "2020-02", 10.0, 9.0)]
    df = spark.createDataFrame(data, ["symbol", "month", "adj_close", "indicator"])
    out = SignalGenerator(MAThresholdStrategy()).transform(df).orderBy("month").collect()
    assert out[0]["signal"] is None      # 均線未成形 → 無訊號
    assert out[1]["action"] is None      # 上一月無訊號 → 無動作
