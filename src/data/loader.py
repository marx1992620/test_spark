"""第 1 層 — DataLoader：多來源可插拔的原始月K取得。

所有 Loader 回傳同一 schema 的 pandas DataFrame：
    symbol, month(YYYY-MM), open_date, close_date, open_raw, close_raw
月開盤 = 當月首交易日開盤；月收盤 = 當月末交易日收盤。
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd
import requests

RAW_COLUMNS = ["symbol", "month", "open_date", "close_date", "open_raw", "close_raw"]


class DataLoader(ABC):
    """原始月K資料來源的抽象介面。新增來源只需實作 load()。"""

    def __init__(self, config, base_dir: Path):
        self.config = config
        self.base_dir = base_dir
        self.symbol = config.symbol
        self.logs: list[str] = []

    @abstractmethod
    def load(self, known_months: frozenset[str] = frozenset()) -> pd.DataFrame:
        """回傳原始月K。known_months：已快取的月份，供來源做增量抓取（可忽略）。"""
        ...

    @staticmethod
    def _daily_to_monthly(daily: pd.DataFrame, symbol: str) -> pd.DataFrame:
        """日K（date, open, close）→ 月K（首日開盤、末日收盤）。"""
        daily = daily.sort_values("date")
        daily["month"] = daily["date"].str.slice(0, 7)
        g = daily.groupby("month", as_index=False)
        monthly = g.agg(
            open_date=("date", "first"), close_date=("date", "last"),
            open_raw=("open", "first"), close_raw=("close", "last"),
        )
        monthly["symbol"] = symbol
        return monthly[RAW_COLUMNS]


class FinMindLoader(DataLoader):
    """線上真實資料（FinMind TaiwanStockPrice），自動彙整為月K。"""

    def load(self, known_months: frozenset[str] = frozenset()) -> pd.DataFrame:
        # FinMind 單一請求即回全歷史，成本固定；快取合併於 pipeline 端處理
        fm = self.config.raw["finmind"]
        params = {"dataset": fm["dataset"], "data_id": self.symbol,
                  "start_date": fm.get("start_date", "2014-10-01")}
        if fm.get("token"):
            params["token"] = fm["token"]
        resp = requests.get(fm["base_url"], params=params, timeout=30)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != 200 or not payload.get("data"):
            raise RuntimeError(f"FinMind 回傳異常：status={payload.get('status')} msg={payload.get('msg')}")
        daily = pd.DataFrame(payload["data"])[["date", "open", "close"]]
        daily = daily[(daily["open"] > 0) & (daily["close"] > 0)]
        self.logs.append(f"[loader:finmind] 取得日K {len(daily)} 列 → 彙整月K")
        return self._daily_to_monthly(daily, self.symbol)


class LocalCsvLoader(DataLoader):
    """本地已彙整月K CSV（欄位：最後交易日, 月K開盤價, 月K收盤價）。"""

    def load(self, known_months: frozenset[str] = frozenset()) -> pd.DataFrame:
        # 本地 CSV 為權威來源，整檔讀入（成本低）；快取合併於 pipeline 端處理
        path = self.base_dir / self.config.raw["local_csv"]["path"]
        df = pd.read_csv(path)
        df.columns = [c.strip().lstrip("﻿") for c in df.columns]
        df = df.rename(columns={"最後交易日": "close_date", "月K開盤價": "open_raw", "月K收盤價": "close_raw"})
        df["close_date"] = pd.to_datetime(df["close_date"], format="mixed").dt.strftime("%Y-%m-%d")
        df["month"] = df["close_date"].str.slice(0, 7)
        df["open_date"] = df["month"] + "-01"   # 近似首交易日（僅供分割當月的還原分類）
        df["symbol"] = self.symbol
        df["open_raw"] = df["open_raw"].astype(float)
        df["close_raw"] = df["close_raw"].astype(float)
        self.logs.append(f"[loader:local_csv] 讀入 {path.name}（{len(df)} 個月）")
        return df[RAW_COLUMNS]


class LocalParquetLoader(DataLoader):
    """本地 parquet（已是原始月K schema），直接讀入。"""

    def load(self, known_months: frozenset[str] = frozenset()) -> pd.DataFrame:
        path = self.base_dir / self.config.raw["local_parquet"]["path"]
        df = pd.read_parquet(path)
        for c in ("open_date", "close_date"):
            df[c] = df[c].astype(str).str.slice(0, 10)   # 統一為 'YYYY-MM-DD' 字串
        df["symbol"] = self.symbol
        self.logs.append(f"[loader:local_parquet] 讀入 {path.name}（{len(df)} 個月）")
        return df[RAW_COLUMNS]


class TwseLoader(DataLoader):
    """證交所 STOCK_DAY 逐月抓取並彙整（保留為可用來源）。"""

    def load(self, known_months: frozenset[str] = frozenset()) -> pd.DataFrame:
        tw = self.config.raw["twse"]
        # 增量：只抓「尚未在快取中」的月份，避免每次重打 TWSE 一百多次
        all_months = _month_range(tw["start_month"], tw["as_of_month"])
        months = [(y, m) for (y, m) in all_months if f"{y:04d}-{m:02d}" not in known_months]
        skipped = len(all_months) - len(months)
        if skipped:
            self.logs.append(f"[loader:twse] 增量：跳過已快取 {skipped} 個月，僅抓 {len(months)} 個月")
        sess = requests.Session()
        rows = []
        for i, (y, m) in enumerate(months):
            params = {"date": f"{y:04d}{m:02d}01", "stockNo": self.symbol, "response": "json"}
            try:
                r = sess.get(tw["endpoint"], params=params, timeout=30,
                             headers={"User-Agent": "Mozilla/5.0 cfd_test"})
                data = r.json().get("data") or []
            except Exception as exc:  # noqa: BLE001
                self.logs.append(f"[loader:twse] {y}-{m:02d} 失敗：{exc}")
                continue
            daily = []
            for rec in data:
                try:
                    iso = _roc_to_iso(rec[0])
                    daily.append((iso, float(str(rec[3]).replace(",", "")), float(str(rec[6]).replace(",", ""))))
                except (ValueError, IndexError):
                    continue
            if daily:
                daily.sort()
                rows.append({"symbol": self.symbol, "month": daily[-1][0][:7],
                             "open_date": daily[0][0], "close_date": daily[-1][0],
                             "open_raw": daily[0][1], "close_raw": daily[-1][2]})
            if i < len(months) - 1:
                time.sleep(tw.get("request_interval_sec", 5))
        self.logs.append(f"[loader:twse] 彙整 {len(rows)} 個月")
        return pd.DataFrame(rows, columns=RAW_COLUMNS)


_LOADERS = {"finmind": FinMindLoader, "local_csv": LocalCsvLoader,
            "local_parquet": LocalParquetLoader, "twse": TwseLoader}


def get_loader(config, base_dir: Path) -> DataLoader:
    """工廠：依 config.data_source 回傳對應 Loader。"""
    src = config.data_source
    if src not in _LOADERS:
        raise ValueError(f"未知的 data_source：{src}（可選 {list(_LOADERS)}）")
    return _LOADERS[src](config, base_dir)


def _roc_to_iso(roc: str) -> str:
    y, m, d = roc.strip().split("/")
    return f"{int(y) + 1911:04d}-{int(m):02d}-{int(d):02d}"


def _month_range(start: str, end: str):
    sy, sm = map(int, start.split("-")); ey, em = map(int, end.split("-"))
    y, m, out = sy, sm, []
    while (y, m) <= (ey, em):
        out.append((y, m)); m += 1
        if m > 12: y, m = y + 1, 1
    return out
