"""輕量計時工具：記錄每個環節耗時（ms），並在結尾印出彙總表。

注意：Spark 為惰性求值（lazy）——withColumn 等轉換只是「建立計畫」（很快），
真正的運算發生在 action（toPandas）。故計時會把「建立計畫」與「觸發執行」分開呈現。
"""
from __future__ import annotations

import time
from contextlib import contextmanager


class Timer:
    def __init__(self, echo: bool = True):
        self.echo = echo
        self.marks: list[tuple[str, float]] = []

    @contextmanager
    def phase(self, name: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            dt = (time.perf_counter() - t0) * 1000
            self.marks.append((name, dt))
            if self.echo:
                print(f"[time] {name:<34}{dt:10.1f} ms", flush=True)

    def summary(self) -> float:
        total = sum(d for _, d in self.marks)
        print("\n===== 各環節耗時彙總 =====")
        for name, dt in self.marks:
            pct = dt / total * 100 if total else 0.0
            bar = "█" * int(pct / 2.5)
            print(f"  {name:<34}{dt:10.1f} ms  {pct:5.1f}%  {bar}")
        print(f"  {'—' * 34}")
        print(f"  {'合計':<34}{total:10.1f} ms")
        return total
