# -*- coding: utf-8 -*-
"""RAR 解压与外部工具探测测试（有真实工具时执行往返验证）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import ArchiveError, detect_format, extract_archive, is_archive
from core import external

TOOL_DIR = Path("/tmp/zipmate_tools")
RAR_BIN = TOOL_DIR / "rar" / "rar"


@pytest.fixture
def rar_env(monkeypatch: pytest.MonkeyPatch):
    if not (TOOL_DIR / "7z").exists() or not RAR_BIN.is_file():
        pytest.skip("本机未安装真实 7-Zip / RAR 测试工具")
    for key in ("ZIPMATE_7Z", "ZIPMATE_7ZZ", "ZIPMATE_UNRAR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ZIPMATE_TOOL_DIR", str(TOOL_DIR))
    return RAR_BIN


def test_detect_rar_formats() -> None:
    assert detect_format("资料.rar") == "rar"
    assert detect_format("资料.part1.rar") == "rar"
    assert is_archive("资料.rar")
    assert is_archive("资料.part1.rar")
    assert detect_format("资料.part01.rar") == "rar"


def test_rar_extract_password_and_unicode(tmp_path: Path, rar_env: Path) -> None:
    src = tmp_path / "中文素材"
    src.mkdir()
    (src / "说明.txt").write_text("RAR 解压中文内容测试", encoding="utf-8")
    (src / "子目录").mkdir()
    (src / "子目录" / "data.bin").write_bytes(bytes(range(256)) * 20)

    archive = tmp_path / "加密.rar"
    subprocess.run(
        [str(rar_env), "a", "-ep1", "-m5", "-y", "-ppass123", str(archive), str(src)],
        check=True,
        capture_output=True,
    )

    dest = tmp_path / "解出"
    names = extract_archive(archive, dest, password="pass123")
    assert names == ["中文素材"]
    assert (dest / "中文素材" / "说明.txt").read_text(encoding="utf-8") == "RAR 解压中文内容测试"
    assert (dest / "中文素材" / "子目录" / "data.bin").read_bytes() == bytes(range(256)) * 20

    with pytest.raises(ArchiveError, match="密码错误"):
        extract_archive(archive, tmp_path / "错密码", password="wrong")


def test_rar_multivolume_extract(tmp_path: Path, rar_env: Path) -> None:
    src = tmp_path / "资料"
    src.mkdir()
    data = os.urandom(100 * 1024)
    (src / "big.bin").write_bytes(data)

    archive = tmp_path / "分卷.rar"
    subprocess.run(
        [str(rar_env), "a", "-ep1", "-m0", "-y", "-v20k", str(archive), str(src)],
        check=True,
        capture_output=True,
    )
    parts = sorted(tmp_path.glob("分卷.part*.rar"))
    assert len(parts) >= 3

    dest = tmp_path / "分卷解出"
    names = extract_archive(parts[0], dest)
    assert names == ["资料"]
    assert (dest / "资料" / "big.bin").read_bytes() == data


def test_missing_rar_tool_gives_friendly_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(external, "find_tool", lambda name: None)
    archive = tmp_path / "x.rar"
    archive.write_bytes(b"Rar!\x1a\x07\x00")
    with pytest.raises(ArchiveError, match="未检测到可用的 RAR 解压工具"):
        extract_archive(archive, tmp_path / "out")


def test_tool_status_shape() -> None:
    status = external.tool_status()
    assert set(status.keys()) == {"extractor"}
