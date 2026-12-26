# -*- coding: utf-8 -*-
"""ZipMate 核心引擎与命令行单元测试。"""

from __future__ import annotations

import io
import os
import sys
import tarfile
import zipfile
from pathlib import Path

import pyzipper
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as cli_main
from core import ArchiveError, compress, detect_format, extract_archive, is_archive
from core.splitter import SplitError, merge_volumes


@pytest.fixture
def sample_tree(tmp_path: Path) -> Path:
    root = tmp_path / "素材"
    root.mkdir()
    (root / "中文文档.txt").write_text("你好，ZipMate！这是一段中文内容。", encoding="utf-8")
    (root / "子目录").mkdir()
    (root / "子目录" / "data.bin").write_bytes(bytes(range(256)) * 40)
    (root / "空目录").mkdir()
    return root


@pytest.mark.parametrize("fmt", ["zip", "tar", "tar.gz", "tar.bz2"])
def test_roundtrip_all_formats(tmp_path: Path, sample_tree: Path, fmt: str) -> None:
    out = compress([sample_tree], tmp_path / f"结果_{fmt}", fmt=fmt)
    assert len(out) == 1
    assert out[0].exists()

    dest = tmp_path / f"解出_{fmt}"
    progress_values: list[float] = []
    names = extract_archive(out[0], dest, progress=lambda v, n: progress_values.append(v))
    assert names == ["素材"]
    assert (dest / "素材" / "中文文档.txt").read_text(encoding="utf-8") == "你好，ZipMate！这是一段中文内容。"
    assert (dest / "素材" / "子目录" / "data.bin").read_bytes() == bytes(range(256)) * 40
    assert (dest / "素材" / "空目录").is_dir()
    assert progress_values and progress_values[-1] == 1.0


def test_zip_aes_encryption(tmp_path: Path, sample_tree: Path) -> None:
    out = compress([sample_tree], tmp_path / "加密.zip", fmt="zip", password="S3cret!密码")[0]
    # 确认确实是 AES-256 加密（extra 字段 0x9901，wz_aes_strength=3）
    with pyzipper.AESZipFile(out) as zf:
        assert any(getattr(i, "wz_aes_strength", None) == 3 for i in zf.infolist())
        assert b"\x01\x99" in zf.infolist()[0].extra

    dest = tmp_path / "解密"
    extract_archive(out, dest, password="S3cret!密码")
    assert (dest / "素材" / "中文文档.txt").exists()

    with pytest.raises(ArchiveError, match="已加密"):
        extract_archive(out, tmp_path / "无密码")
    with pytest.raises(ArchiveError, match="密码错误"):
        extract_archive(out, tmp_path / "错密码", password="wrong")


def test_tar_rejects_password(tmp_path: Path, sample_tree: Path) -> None:
    with pytest.raises(ArchiveError, match="不支持密码"):
        compress([sample_tree], tmp_path / "x.tar.gz", fmt="tar.gz", password="123")


def test_multivolume_split_and_extract(tmp_path: Path, sample_tree: Path) -> None:
    # 生成约 300KB 数据，按 0.05 MB 分卷确保产生多卷
    big = tmp_path / "big.dat"
    big.write_bytes(os.urandom(300 * 1024))
    parts = compress([big], tmp_path / "分卷.zip", fmt="zip", volume_mb=0.05)
    assert len(parts) >= 4
    assert [p.name for p in parts] == [f"分卷.zip.{i:03d}" for i in range(1, len(parts) + 1)]
    assert not (tmp_path / "分卷.zip").exists()

    dest = tmp_path / "分卷解出"
    extract_archive(parts[0], dest)
    assert (dest / "big.dat").read_bytes() == big.read_bytes()

    merged = merge_volumes(parts[2], tmp_path / "重组.zip")
    assert merged.exists()
    with zipfile.ZipFile(merged) as zf:
        assert zf.read("big.dat") == big.read_bytes()

    # 缺少一卷时应报错
    parts[1].unlink()
    with pytest.raises(SplitError, match="分卷不完整"):
        merge_volumes(parts[0], tmp_path / "坏重组.zip")


def test_path_traversal_zip_blocked(tmp_path: Path) -> None:
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    with pytest.raises(ArchiveError, match="不安全"):
        extract_archive(evil, tmp_path / "安全目录")
    assert not (tmp_path / "escape.txt").exists()


def test_path_traversal_tar_blocked(tmp_path: Path) -> None:
    evil = tmp_path / "evil.tar"
    with tarfile.open(evil, "w") as tf:
        info = tarfile.TarInfo("../../escape.txt")
        data = b"bad"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    with pytest.raises(ArchiveError, match="不安全"):
        extract_archive(evil, tmp_path / "安全目录")
    assert not (tmp_path / "escape.txt").exists()


def test_detect_format() -> None:
    assert detect_format("a.zip") == "zip"
    assert detect_format("a.TAR.GZ") == "tar.gz"
    assert detect_format("a.tgz") == "tar.gz"
    assert detect_format("a.tbz2") == "tar.bz2"
    assert detect_format("a.txt") is None
    assert is_archive("a.zip.001")
    assert not is_archive("a.txt")


def test_cli_compress_and_extract(tmp_path: Path, sample_tree: Path, capsys: pytest.CaptureFixture) -> None:
    rc = cli_main(["--compress", str(sample_tree), "--out", str(tmp_path / "cli.zip"), "--fmt", "zip"])
    assert rc == 0
    assert (tmp_path / "cli.zip").exists()
    rc = cli_main(["--extract", str(tmp_path / "cli.zip"), "--out", str(tmp_path / "cli_out")])
    assert rc == 0
    assert (tmp_path / "cli_out" / "素材" / "中文文档.txt").exists()
    encrypted = compress([sample_tree], tmp_path / "cli_enc.zip", password="right")[0]
    rc = cli_main(["--extract", str(encrypted), "--out", str(tmp_path / "cli_bad"), "--password", "wrong"])
    assert rc == 1
    assert "错误" in capsys.readouterr().err
