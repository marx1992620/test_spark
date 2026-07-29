"""從臺灣證券交易所 (TWSE) 取得月K開盤/收盤價，存成本地 parquet。

資料源：STOCK_DAY（每月日成交資料）
  https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date=YYYYMMDD&stockNo=00631L&response=json
逐月抓取 → 取「當月第一個交易日開盤、最後一個交易日收盤」彙整為月K → 寫 parquet。

用法：
  python3 scripts/fetch_twse_monthly.py                          # 預設 00631L，2014-10 至今
  python3 scripts/fetch_twse_monthly.py --stock 0050 --start 2020-01 --end 2024-12
  python3 scripts/fetch_twse_monthly.py --out data/0050_monthly.parquet --append

輸出欄位（與回測管線的原始月K schema 相容）：
  symbol, month(YYYY-MM), open_date, close_date, open_raw, close_raw
"""
from __future__ import annotations

import argparse
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ENDPOINT = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
COLUMNS = ["symbol", "month", "open_date", "close_date", "open_raw", "close_raw"]


def roc_to_iso(roc: str) -> str:
    """民國年日期 '113/03/01' → 西元 '2024-03-01'。"""
    y, m, d = roc.strip().split("/")
    return f"{int(y) + 1911:04d}-{int(m):02d}-{int(d):02d}"


def month_range(start: str, end: str):
    """產生 (year, month) 從 start 到 end（含），格式 'YYYY-MM'。"""
    sy, sm = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    y, m = sy, sm
    while (y, m) <= (ey, em):
        yield y, m
        m += 1
        if m > 12:
            y, m = y + 1, 1


def fetch_month(stock: str, year: int, month: int,
                session: requests.Session | None = None) -> dict | None:
    """抓取某股票某月的日資料，彙整為一列月K。無資料回傳 None。"""
    sess = session or requests.Session()
    resp = sess.get(
        ENDPOINT,
        params={"date": f"{year:04d}{month:02d}01", "stockNo": stock, "response": "json"},
        headers={"User-Agent": "Mozilla/5.0 (twse monthly fetcher)"},
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("stat") != "OK" or not payload.get("data"):
        return None  # 該月無資料（未上市 / 未來月份 / 休市）

    daily = []
    for row in payload["data"]:
        try:
            iso = roc_to_iso(row[0])
            op = float(str(row[3]).replace(",", ""))   # 開盤價（欄位索引 3）
            cl = float(str(row[6]).replace(",", ""))   # 收盤價（欄位索引 6）
        except (ValueError, IndexError):
            continue  # 跳過無成交/格式異常的日
        daily.append((iso, op, cl))
    if not daily:
        return None

    daily.sort(key=lambda x: x[0])
    first, last = daily[0], daily[-1]
    return {
        "symbol": stock,
        "month": last[0][:7],
        "open_date": first[0],          # 當月首交易日
        "close_date": last[0],          # 當月末交易日
        "open_raw": first[1],           # 月開盤 = 首交易日開盤
        "close_raw": last[2],           # 月收盤 = 末交易日收盤
    }


def crawl(stock: str, start: str, end: str, interval: float = 3.0) -> pd.DataFrame:
    """逐月抓取並回傳月K DataFrame（含速率限制）。"""
    sess = requests.Session()
    months = list(month_range(start, end))
    rows = []
    for i, (y, m) in enumerate(months):
        tag = f"{y}-{m:02d}"
        try:
            rec = fetch_month(stock, y, m, sess)
        except Exception as exc:  # noqa: BLE001 - 記錄後續抓
            print(f"  [{tag}] 失敗：{exc}")
            rec = None
        if rec:
            rows.append(rec)
            print(f"  [{tag}] 開 {rec['open_raw']:>8} 收 {rec['close_raw']:>8}")
        else:
            print(f"  [{tag}] 無資料，略過")
        if i < len(months) - 1:
            time.sleep(interval)  # TWSE 有速率限制（約 3 次/5 秒）
    return pd.DataFrame(rows, columns=COLUMNS)


def main() -> int:
    today = date.today()
    ap = argparse.ArgumentParser(description="TWSE 月K開/收盤價爬蟲 → parquet")
    ap.add_argument("--stock", default="00631L", help="股票代號（預設 00631L）")
    ap.add_argument("--start", default="2014-10", help="起始月 YYYY-MM（預設 2014-10）")
    ap.add_argument("--end", default=f"{today.year}-{today.month:02d}", help="結束月 YYYY-MM（預設當月）")
    ap.add_argument("--out", default=None, help="輸出 parquet 路徑（預設 data/<stock>_monthly.parquet）")
    ap.add_argument("--interval", type=float, default=3.0, help="每次請求間隔秒數（預設 3）")
    ap.add_argument("--append", action="store_true", help="與既有 parquet 合併（依 month 去重）")
    args = ap.parse_args()

    base = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else base / "data" / f"{args.stock}_monthly.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"抓取 {args.stock}｜{args.start} ~ {args.end}｜間隔 {args.interval}s")
    df = crawl(args.stock, args.start, args.end, args.interval)

    if args.append and out.exists():
        df = pd.concat([pd.read_parquet(out), df], ignore_index=True)

    df = df.drop_duplicates("month", keep="last").sort_values("month").reset_index(drop=True)
    df.to_parquet(out, index=False)
    print(f"\n完成：{len(df)} 個月 → {out}")
    if len(df):
        print(df.head(2).to_string(index=False))
        print("...")
        print(df.tail(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
