# -*- coding: utf-8 -*-
"""分卷压缩与合并模块。

分卷命名规则：<完整压缩包名>.001 / .002 / ...
例如 报告.zip.001、报告.zip.002，合并后还原为 报告.zip。
使用三位数字序号，最多 999 卷（按每卷 10MB 计算可支持约 10GB 数据）。
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Callable

ProgressCallback = Callable[[float, str], None]

VOLUME_RE = re.compile(r"^(?P<base>.+)\.(?P<num>\d{3})$")
CHUNK_SIZE = 1024 * 1024  # 1 MiB


class SplitError(Exception):
    """分卷相关错误。"""


def split_file(
    src: Path | str,
    volume_mb: float,
    progress: ProgressCallback | None = None,
    keep_original: bool = False,
) -> list[Path]:
    """把单个压缩包按指定大小切片。

    :param src: 完整压缩包路径
    :param volume_mb: 每卷大小（MB），必须 > 0
    :param progress: 进度回调 (0..1, 描述)
    :param keep_original: 是否保留切片前的完整压缩包
    :return: 生成的分卷路径列表
    """
    src = Path(src)
    if not src.is_file():
        raise SplitError(f"找不到待分卷的文件：{src}")
    volume_size = int(volume_mb * 1024 * 1024)
    if volume_size <= 0:
        raise SplitError("分卷大小必须大于 0 MB")

    total = src.stat().st_size
    if total == 0:
        raise SplitError("空文件无需分卷")

    parts: list[Path] = []
    index = 1
    written_total = 0

    with src.open("rb") as reader:
        while True:
            remaining = total - written_total
            if remaining <= 0:
                break
            to_write = min(volume_size, remaining)
            part_path = src.with_name(f"{src.name}.{index:03d}")
            if part_path.exists():
                part_path.unlink()
            with part_path.open("wb") as writer:
                left = to_write
                while left > 0:
                    chunk = reader.read(min(CHUNK_SIZE, left))
                    if not chunk:
                        break
                    writer.write(chunk)
                    left -= len(chunk)
            written_total += to_write
            parts.append(part_path)
            if progress:
                progress(min(written_total / total, 1.0), f"生成分卷 {part_path.name}")
            index += 1
            if index > 999:
                raise SplitError("分卷数量超过 999，请增大每卷大小")

    if not keep_original:
        src.unlink(missing_ok=True)
    return parts


def collect_volumes(first_volume: Path | str) -> list[Path]:
    """根据任一卷路径，按序收集同一组全部分卷并校验连续性。"""
    first_volume = Path(first_volume)
    match = VOLUME_RE.match(first_volume.name)
    if not match:
        raise SplitError(f"不是有效的分卷文件名：{first_volume.name}")
    base = match.group("base")
    parent = first_volume.parent

    all_matches: list[tuple[int, Path]] = []
    for item in parent.iterdir():
        if not item.is_file():
            continue
        m = VOLUME_RE.match(item.name)
        if m and m.group("base") == base:
            all_matches.append((int(m.group("num")), item))
    all_matches.sort(key=lambda x: x[0])

    if not all_matches:
        raise SplitError("未找到分卷文件")
    nums = [n for n, _ in all_matches]
    if nums[0] != 1 or nums != list(range(1, len(nums) + 1)):
        missing = sorted(set(range(1, max(nums) + 1)) - set(nums))
        raise SplitError(f"分卷不完整，缺少卷号：{missing}")

    return [p for _, p in all_matches]


def merge_volumes(
    first_volume: Path | str,
    out_path: Path | str | None = None,
    progress: ProgressCallback | None = None,
    remove_parts: bool = False,
) -> Path:
    """把分卷按顺序合并回完整压缩包。

    :param first_volume: 任一分卷路径（通常是 .001）
    :param out_path: 输出路径，默认去掉 .NNN 后缀
    :param remove_parts: 合并成功后是否删除分卷
    """
    first_volume = Path(first_volume)
    match = VOLUME_RE.match(first_volume.name)
    if not match:
        raise SplitError(f"不是有效的分卷文件名：{first_volume.name}")

    parts = collect_volumes(first_volume)
    total = sum(p.stat().st_size for p in parts)
    target = Path(out_path) if out_path else first_volume.with_name(match.group("base"))
    if target.resolve() in {p.resolve() for p in parts}:
        raise SplitError("输出路径不能与分卷文件相同")

    written = 0
    with target.open("wb") as writer:
        for part in parts:
            with part.open("rb") as reader:
                while True:
                    chunk = reader.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    writer.write(chunk)
                    written += len(chunk)
                    if progress:
                        progress(min(written / max(total, 1), 1.0), f"合并 {part.name}")

    if remove_parts:
        for part in parts:
            part.unlink(missing_ok=True)
    return target


def cleanup_files(paths: list[Path]) -> None:
    """清理临时文件，忽略不存在的路径。"""
    for p in paths:
        try:
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink(missing_ok=True)
        except OSError as exc:  # pragma: no cover - 仅异常场景
            raise SplitError(f"清理临时文件失败：{p}（{exc}）") from exc
