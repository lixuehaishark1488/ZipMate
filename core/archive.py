# -*- coding: utf-8 -*-
"""ZipMate 核心压缩/解压引擎。

支持格式：ZIP（含 AES-256 加密）、TAR、TAR.GZ、TAR.BZ2；
支持分卷压缩、分卷自动合并、中文文件名、进度回调与路径穿越防护。
"""

from __future__ import annotations

import os
import shutil
import stat
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import pyzipper

from .splitter import split_file, merge_volumes, collect_volumes, SplitError
from .external import ExternalToolError, extract_rar, tool_status

ProgressCallback = Callable[[float, str], None]

FORMAT_SUFFIXES = {
    "zip": ".zip",
    "tar": ".tar",
    "tar.gz": ".tar.gz",
    "tar.bz2": ".tar.bz2",
}

# 按后缀长度降序匹配，保证 .tar.gz 不会先被识别成 .gz
EXTRACT_SUFFIXES = sorted(
    (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tbz", ".rar"),
    key=len,
    reverse=True,
)


class ArchiveError(Exception):
    """压缩/解压过程中的业务错误。"""


@dataclass
class Entry:
    src: Path
    arcname: str
    size: int
    is_dir: bool


def detect_format(path: Path | str) -> str | None:
    """根据文件名推断归档格式，返回 FORMAT_SUFFIXES 的键；无法识别返回 None。"""
    name = str(path).lower()
    for suffix in EXTRACT_SUFFIXES:
        if name.endswith(suffix):
            if suffix in (".tgz", ".tbz2", ".tbz"):
                return "tar.gz" if suffix == ".tgz" else "tar.bz2"
            return suffix.lstrip(".")
    return None


def is_archive(path: Path | str) -> bool:
    """判断路径是否为支持的压缩包（含 .001 分卷）。"""
    name = Path(path).name.lower()
    if detect_format(name):
        return True
    import re
    return bool(re.match(r"^.+\.\d{3}$", name))


def _normalize_output(output: Path | str, fmt: str) -> Path:
    out = Path(output)
    suffix = FORMAT_SUFFIXES.get(fmt)
    if suffix is None:
        raise ArchiveError(f"不支持的压缩格式：{fmt}")
    if not out.name.lower().endswith(suffix.lower()):
        out = out.with_name(out.name + suffix)
    return out


def _collect_entries(sources: Sequence[Path | str]) -> list[Entry]:
    """收集待压缩的文件与目录，生成归档内相对路径。"""
    entries: list[Entry] = []
    seen: dict[str, Path] = {}

    def add_entry(src: Path, arcname: str, is_dir: bool) -> None:
        arcname = arcname.strip("/")
        if not arcname:
            return
        if arcname in seen:
            raise ArchiveError(f"归档内出现重名条目「{arcname}」，请重命名后再压缩")
        seen[arcname] = src
        entries.append(Entry(src=src, arcname=arcname, size=0 if is_dir else src.stat().st_size, is_dir=is_dir))

    for raw in sources:
        src = Path(raw)
        if not src.exists():
            raise ArchiveError(f"找不到要压缩的文件或文件夹：{src}")
        if src.is_symlink():
            continue  # 跳过符号链接，避免打包外部路径
        if src.is_file():
            add_entry(src, src.name, False)
        elif src.is_dir():
            add_entry(src, src.name, True)
            for item in sorted(src.rglob("*"), key=lambda p: str(p)):
                if item.is_symlink():
                    continue
                rel = item.relative_to(src).as_posix()
                arcname = f"{src.name}/{rel}"
                add_entry(item, arcname, item.is_dir())
        else:
            raise ArchiveError(f"不支持的文件类型：{src}")

    if not entries:
        raise ArchiveError("没有可压缩的有效文件")
    return entries


def _write_zip(
    entries: list[Entry],
    dest: Path,
    password: str | None,
    compresslevel: int,
    progress: ProgressCallback | None,
) -> None:
    total = sum(e.size for e in entries) or 1
    done = 0
    if password:
        zf = pyzipper.AESZipFile(
            dest,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=compresslevel,
            allowZip64=True,
            encryption=pyzipper.WZ_AES,
            encryption_kwargs={"nbits": 256},
        )
    else:
        zf = zipfile.ZipFile(
            dest,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=compresslevel,
            allowZip64=True,
        )
    with zf:
        if password:
            zf.setpassword(password.encode("utf-8"))
        for entry in entries:
            if entry.is_dir:
                zf.writestr(entry.arcname + "/", b"")
            else:
                zf.write(entry.src, arcname=entry.arcname)
                done += entry.size
                if progress:
                    progress(min(done / total, 1.0), entry.arcname)
    if progress:
        progress(1.0, "ZIP 生成完成")


def _write_tar(
    entries: list[Entry],
    dest: Path,
    fmt: str,
    compresslevel: int,
    progress: ProgressCallback | None,
) -> None:
    mode = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2"}[fmt]
    kwargs: dict[str, object] = {"format": tarfile.PAX_FORMAT}
    if fmt != "tar":
        kwargs["compresslevel"] = compresslevel
    total = sum(e.size for e in entries) or 1
    done = 0
    with tarfile.open(dest, mode, **kwargs) as tf:  # type: ignore[arg-type]
        for entry in entries:
            tf.add(entry.src, arcname=entry.arcname, recursive=False)
            if not entry.is_dir:
                done += entry.size
                if progress:
                    progress(min(done / total, 1.0), entry.arcname)
    if progress:
        progress(1.0, f"{fmt.upper()} 生成完成")


def compress(
    sources: Sequence[Path | str],
    output: Path | str,
    fmt: str = "zip",
    password: str | None = None,
    compresslevel: int = 6,
    volume_mb: float | None = None,
    progress: ProgressCallback | None = None,
) -> list[Path]:
    """压缩文件或文件夹，返回实际生成的文件路径列表。

    :param sources: 待压缩的一个或多个路径
    :param output: 输出文件路径（不含后缀时自动补全）
    :param fmt: zip / tar / tar.gz / tar.bz2
    :param password: 密码，仅 ZIP 支持（AES-256）
    :param compresslevel: 压缩级别 0~9
    :param volume_mb: 分卷大小（MB）；为 None 表示不分卷
    :param progress: 进度回调 (0..1, 当前条目名)
    """
    fmt = fmt.lower()
    if fmt not in FORMAT_SUFFIXES:
        raise ArchiveError(f"不支持的压缩格式：{fmt}")
    if password and fmt != "zip":
        raise ArchiveError("TAR / TAR.GZ / TAR.BZ2 不支持密码加密，请改用 ZIP 格式")
    if not (0 <= compresslevel <= 9):
        raise ArchiveError("压缩级别须为 0~9")

    dest = _normalize_output(output, fmt)
    dest.parent.mkdir(parents=True, exist_ok=True)
    entries = _collect_entries(sources)

    if dest.exists():
        dest.unlink()

    try:
        if fmt == "zip":
            _write_zip(entries, dest, password or None, compresslevel, progress)
        else:
            _write_tar(entries, dest, fmt, compresslevel, progress)

        if volume_mb is not None:
            return split_file(dest, volume_mb, progress=progress)
        return [dest]
    except SplitError as exc:
        raise ArchiveError(str(exc)) from exc
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def _check_member_path(dest_root: Path, name: str) -> Path:
    """校验归档成员路径，防止 zip-slip / tar-slip 路径穿越。"""
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        raise ArchiveError(f"归档包含不安全的绝对路径：{name}")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ArchiveError(f"归档包含不安全的上级目录引用：{name}")
    target = (dest_root / Path(*parts)).resolve() if parts else dest_root.resolve()
    root = dest_root.resolve()
    if target != root and root not in target.parents:
        raise ArchiveError(f"归档成员越出目标目录：{name}")
    return target


def _is_zip_encrypted(info: zipfile.ZipInfo) -> bool:
    return bool(info.flag_bits & 0x1)


def _extract_zip(
    zf_path: Path,
    dest_dir: Path,
    password: str | None,
    progress: ProgressCallback | None,
    offset: float = 0.0,
    scale: float = 1.0,
) -> list[str]:
    top_names: list[str] = []
    try:
        zf = pyzipper.AESZipFile(zf_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError(f"无法读取 ZIP 文件：{exc}") from exc

    with zf:
        infos = zf.infolist()
        total = sum(i.file_size for i in infos) or 1
        done = 0

        for info in infos:
            # 先做安全检查，再创建任何目录或文件
            target = _check_member_path(dest_dir, info.filename)
            if _is_zip_encrypted(info) and not password:
                raise ArchiveError("该压缩包已加密，请输入密码")
            if password:
                zf.setpassword(password.encode("utf-8"))
            if info.is_dir() or info.filename.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ArchiveError(f"归档包含不支持的符号链接：{info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with zf.open(info) as reader, target.open("wb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
            except (RuntimeError, zipfile.BadZipFile, ValueError) as exc:
                msg = str(exc).lower()
                if password and any(k in msg for k in ("password", "decrypt", "crc", "bad")):
                    raise ArchiveError("密码错误，或该压缩包使用了本软件不支持的加密方式") from exc
                raise ArchiveError(f"解压失败：{info.filename}（{exc}）") from exc
            done += info.file_size
            if progress:
                progress(min(offset + scale * done / total, 1.0), info.filename)
            rel = Path(info.filename.replace("\\", "/").strip("/")).parts
            if rel and rel[0] not in top_names:
                top_names.append(rel[0])
    if progress:
        progress(1.0, "解压完成")
    return top_names


def _extract_tar(
    tar_path: Path,
    dest_dir: Path,
    progress: ProgressCallback | None,
    offset: float = 0.0,
    scale: float = 1.0,
) -> list[str]:
    top_names: list[str] = []
    try:
        tf = tarfile.open(tar_path, "r:*")
    except tarfile.TarError as exc:
        raise ArchiveError(f"无法读取 TAR 归档：{exc}") from exc

    with tf:
        members = tf.getmembers()
        total = sum(m.size for m in members) or 1
        done = 0
        for member in members:
            target = _check_member_path(dest_dir, member.name)
            if member.issym() or member.islnk() or member.isdev():
                raise ArchiveError(f"归档包含不安全的链接或设备节点：{member.name}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                reader = tf.extractfile(member)
                if reader is None:
                    raise ArchiveError(f"无法读取归档成员：{member.name}")
                with reader, target.open("wb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
                done += member.size
                if progress:
                    progress(min(offset + scale * done / total, 1.0), member.name)
            rel = Path(member.name.replace("\\", "/").strip("/")).parts
            if rel and rel[0] not in top_names:
                top_names.append(rel[0])
    if progress:
        progress(1.0, "解压完成")
    return top_names


def extract_archive(
    archive: Path | str,
    dest_dir: Path | str,
    password: str | None = None,
    progress: ProgressCallback | None = None,
) -> list[str]:
    """解压归档文件（自动识别并合并分卷），返回解压出的顶层项目名。"""
    src = Path(archive)
    dest = Path(dest_dir)
    if not src.exists():
        raise ArchiveError(f"找不到压缩包：{src}")

    dest.mkdir(parents=True, exist_ok=True)
    temp_merged: Path | None = None

    try:
        # 分卷：收集全部分卷并先合并到临时文件
        import re
        if re.match(r"^.+\.\d{3}$", src.name):
            parts = collect_volumes(src)
            tmp_dir = Path(tempfile.mkdtemp(prefix="zipmate_"))
            base = re.match(r"^(.+)\.\d{3}$", src.name).group(1)  # type: ignore[union-attr]
            temp_merged = tmp_dir / base
            merge_volumes(parts[0], temp_merged, progress=lambda p, n: progress and progress(p * 0.3, n))
            actual = temp_merged
            offset, scale = 0.3, 0.7
        else:
            actual = src
            offset, scale = 0.0, 1.0

        fmt = detect_format(actual.name)
        if fmt == "zip":
            return _extract_zip(actual, dest, password, progress, offset, scale)
        if fmt in ("tar", "tar.gz", "tar.bz2"):
            return _extract_tar(actual, dest, progress, offset, scale)
        if fmt == "rar":
            try:
                return extract_rar(actual, dest, password, progress)
            except ExternalToolError as exc:
                raise ArchiveError(str(exc)) from exc
        raise ArchiveError(f"不支持的压缩包格式：{actual.name}")
    except SplitError as exc:
        raise ArchiveError(str(exc)) from exc
    finally:
        if temp_merged is not None:
            temp_merged.unlink(missing_ok=True)
            temp_merged.parent.rmdir()
