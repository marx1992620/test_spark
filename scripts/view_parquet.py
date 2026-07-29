"""快速檢視 parquet：印成表格、看 schema、或轉 CSV。

用法：
  python3 scripts/view_parquet.py data/raw_monthly.parquet            # 全部列，表格
  python3 scripts/view_parquet.py <path> --info                       # schema / 型別 / 形狀
  python3 scripts/view_parquet.py <path> --head 10                    # 前 10 列
  python3 scripts/view_parquet.py <path> --tail 10                    # 後 10 列
  python3 scripts/view_parquet.py <path> --cols month,close_raw       # 只看某些欄
  python3 scripts/view_parquet.py <path> --csv                        # 印成 CSV 到畫面
  python3 scripts/view_parquet.py <path> --csv out.csv                # 存成 CSV 檔
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def main() -> int:
    ap = argparse.ArgumentParser(description="快速檢視 parquet")
    ap.add_argument("path", help="parquet 檔（或 Spark parquet 目錄）")
    ap.add_argument("--info", action="store_true", help="只看 schema / 型別 / 形狀")
    ap.add_argument("--head", type=int, metavar="N", help="只看前 N 列")
    ap.add_argument("--tail", type=int, metavar="N", help="只看後 N 列")
    ap.add_argument("--cols", help="只看這些欄（逗號分隔）")
    ap.add_argument("--csv", nargs="?", const="-", metavar="OUT",
                    help="轉 CSV；不接路徑印到畫面，接路徑則存檔")
    args = ap.parse_args()

    path = Path(args.path)
    if not path.exists():
        print(f"[錯誤] 找不到：{path}")
        return 1

    df = pd.read_parquet(path)
    if args.cols:
        want = [c.strip() for c in args.cols.split(",")]
        df = df[[c for c in want if c in df.columns]]
    if args.head:
        df = df.head(args.head)
    elif args.tail:
        df = df.tail(args.tail)

    if args.info:
        print(f"檔案：{path}")
        print(f"形狀：{df.shape[0]} 列 × {df.shape[1]} 欄")
        print("\n欄位 / 型別：")
        print(df.dtypes.to_string())
        return 0

    if args.csv is not None:
        if args.csv == "-":
            print(df.to_csv(index=False), end="")
        else:
            df.to_csv(args.csv, index=False, encoding="utf-8-sig")
            print(f"已存：{args.csv}（{len(df)} 列）")
        return 0

    # 表格：顯示全部列/欄、不截斷寬度
    with pd.option_context("display.max_rows", None, "display.max_columns", None,
                           "display.width", None, "display.max_colwidth", None):
        print(f"檔案：{path}｜{df.shape[0]} 列 × {df.shape[1]} 欄\n")
        print(df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
