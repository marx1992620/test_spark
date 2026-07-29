"""raw_monthly.parquet 讀寫與「增量爬蟲」實測工具。

流程：--show 看內容 → --delete-june 刪掉 6 月 → --crawl 跑增量爬蟲補回缺月。
增量爬蟲會讀既有快取，只向 TWSE 抓「快取中沒有」的月份，再原子合併寫回。

用法：
  python3 scripts/test_raw_cache.py --show                 # 顯示目前快取
  python3 scripts/test_raw_cache.py --delete-june          # 刪除所有 6 月 (…-06)
  python3 scripts/test_raw_cache.py --delete 2025-06       # 刪除指定月份
  python3 scripts/test_raw_cache.py --crawl                # 增量爬蟲補回缺月 (TWSE)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.config import load_config              # noqa: E402
from src.data.loader import RAW_COLUMNS, TwseLoader  # noqa: E402
from src.io_utils import write_parquet_atomic   # noqa: E402


def cache_path() -> Path:
    return BASE / load_config(BASE).raw["paths"]["raw_cache"]


def read_cache() -> pd.DataFrame:
    p = cache_path()
    if not p.exists():
        print(f"[錯誤] 找不到 {p}。請先執行 ./run.sh 產生快取。")
        sys.exit(1)
    return pd.read_parquet(p)


def show():
    df = read_cache().sort_values("month").reset_index(drop=True)
    months = df["month"].tolist()
    junes = [m for m in months if m.endswith("-06")]
    print(f"快取：{cache_path()}")
    print(f"月份數：{len(df)}｜區間：{months[0]} ~ {months[-1]}")
    print(f"6 月份（-06）：{junes if junes else '（無）'}")
    print("\n前 3 列 / 後 3 列：")
    print(df.head(3).to_string(index=False))
    print("...")
    print(df.tail(3).to_string(index=False))


def delete(months_to_del: list[str]):
    df = read_cache()
    before = len(df)
    removed = sorted(set(df["month"]) & set(months_to_del))
    df = df[~df["month"].isin(months_to_del)].sort_values("month").reset_index(drop=True)
    write_parquet_atomic(df, cache_path())
    print(f"已刪除 {len(removed)} 個月：{removed}")
    print(f"月份數：{before} → {len(df)}（原子寫回 {cache_path().name}）")


def crawl():
    """增量爬蟲：讀快取 → 只抓缺月（TWSE）→ 原子合併寫回。"""
    cfg = load_config(BASE)
    existing = read_cache()
    known = frozenset(existing["month"])
    tw = cfg.raw["twse"]
    print(f"增量爬蟲（TWSE）｜範圍 {tw['start_month']} ~ {tw['as_of_month']}｜"
          f"快取已有 {len(known)} 個月")

    loader = TwseLoader(cfg, BASE)
    fetched = loader.load(known_months=known)     # 只抓 known 以外的月份
    for line in loader.logs:
        print(" ", line)

    if fetched.empty:
        print("→ 沒有缺月需要抓取（快取已完整）。")
        return
    merged = (pd.concat([existing, fetched], ignore_index=True)[RAW_COLUMNS]
              .drop_duplicates("month", keep="last").sort_values("month").reset_index(drop=True))
    write_parquet_atomic(merged, cache_path())
    print(f"\n補回 {len(fetched)} 個月：{sorted(fetched['month'])}")
    print("補回的資料：")
    print(fetched.sort_values("month").to_string(index=False))
    print(f"月份數：{len(existing)} → {len(merged)}（原子寫回 {cache_path().name}）")


def main() -> int:
    ap = argparse.ArgumentParser(description="raw_monthly.parquet 增量爬蟲實測工具")
    ap.add_argument("--show", action="store_true", help="顯示目前快取內容")
    ap.add_argument("--delete-june", action="store_true", help="刪除所有 6 月份（…-06）")
    ap.add_argument("--delete", metavar="YYYY-MM", nargs="+", help="刪除指定月份")
    ap.add_argument("--crawl", action="store_true", help="增量爬蟲補回缺月（TWSE）")
    args = ap.parse_args()

    did = False
    if args.delete_june:
        months = [m for m in read_cache()["month"] if m.endswith("-06")]
        delete(months); did = True
    if args.delete:
        delete(args.delete); did = True
    if args.crawl:
        crawl(); did = True
    if args.show or not did:
        show()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
