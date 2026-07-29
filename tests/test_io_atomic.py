"""原子寫入：覆跑安全、失敗不壞既有檔、無暫存殘留。"""
import pytest

from src.io_utils import atomic_write, write_text_atomic


def test_atomic_write_ok_no_tmp(tmp_path):
    p = tmp_path / "out.txt"
    write_text_atomic(p, "hello")
    assert p.read_text() == "hello"
    assert not any(f.suffix == ".tmp" for f in tmp_path.iterdir())   # 無殘留暫存


def test_atomic_write_failure_preserves_existing(tmp_path):
    p = tmp_path / "out.txt"
    write_text_atomic(p, "good")                                     # 既有完整檔

    def boom(_tmp):
        raise RuntimeError("fail mid-write")

    with pytest.raises(RuntimeError):
        atomic_write(p, boom)

    assert p.read_text() == "good"                                   # 舊檔未被破壞
    assert not any(f.suffix == ".tmp" for f in tmp_path.iterdir())   # 暫存已清
