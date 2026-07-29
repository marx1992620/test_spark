"""原子寫入工具：先寫同目錄暫存檔，再 os.replace 到目標。

os.replace 在同一檔案系統上是**原子操作**——因此：
  - 覆跑/中斷永遠不會留下半寫壞檔（要嘛舊檔完整、要嘛新檔完整）。
  - 讀者永遠看到完整檔案（原子發布）。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Callable

import pandas as pd


def atomic_write(path: str | Path, write_fn: Callable[[Path], None]) -> Path:
    """用 write_fn 把內容寫到同目錄暫存檔，成功後原子換名到 path。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        write_fn(tmp)
        os.replace(tmp, path)          # 原子換名
        return path
    finally:
        if tmp.exists():
            tmp.unlink()               # 失敗時清掉暫存，不動到既有檔


def write_text_atomic(path: str | Path, text: str, encoding: str = "utf-8") -> Path:
    return atomic_write(path, lambda p: p.write_text(text, encoding=encoding))


def write_parquet_atomic(df: pd.DataFrame, path: str | Path) -> Path:
    return atomic_write(path, lambda p: df.to_parquet(p, index=False))


def write_csv_atomic(df: pd.DataFrame, path: str | Path, encoding: str = "utf-8-sig") -> Path:
    return atomic_write(path, lambda p: df.to_csv(p, index=False, encoding=encoding))
