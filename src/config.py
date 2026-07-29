"""設定載入：把 settings.yaml 讀成一個結構化的設定物件。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass
class AppConfig:
    raw: dict[str, Any]
    base_dir: Path = BASE_DIR

    # 常用捷徑
    @property
    def symbol(self) -> str:
        return self.raw["symbol"]

    @property
    def shares_per_lot(self) -> int:
        return int(self.raw.get("shares_per_lot", 1000))

    @property
    def lots_per_buy(self) -> int:
        return int(self.raw.get("lots_per_buy", 1))

    @property
    def data_source(self) -> str:
        return self.raw.get("data_source", "local_csv")

    @property
    def strategy(self) -> dict:
        return self.raw["strategy"]

    @property
    def ma_window(self) -> int:
        return int(self.raw["strategy"]["window"])

    @property
    def performance(self) -> dict:
        return self.raw.get("performance", {"periods_per_year": 12, "risk_free_rate": 0.0})

    def path(self, key: str) -> Path:
        return self.base_dir / self.raw["paths"][key]

    def get(self, *keys, default=None):
        cur: Any = self.raw
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur


def load_config(base_dir: Path = BASE_DIR) -> AppConfig:
    with open(base_dir / "config" / "settings.yaml", encoding="utf-8") as f:
        return AppConfig(raw=yaml.safe_load(f), base_dir=base_dir)
