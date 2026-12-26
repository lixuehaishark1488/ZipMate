# -*- coding: utf-8 -*-
"""外部工具探测与 RAR 解压支持。

RAR 为专有格式，本软件只提供 RAR 解压（不提供 RAR 压缩）：
优先 7-Zip（支持 RAR4/RAR5），其次 unrar / unar / bsdtar。
支持通过环境变量 ZIPMATE_7Z / ZIPMATE_7ZZ / ZIPMATE_UNRAR / ZIPMATE_TOOL_DIR
指定工具路径，便于自定义安装位置。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

ProgressCallback = Callable[[float, str], None]

WIN_TOOL_PATHS: dict[str, tuple[str, ...]] = {
    "7z": (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"),
    "unrar": (r"C:\Program Files\WinRAR\UnRAR.exe", r"C:\Program Files (x86)\WinRAR\UnRAR.exe"),
}

EXTRACTOR_NAMES = ("7z", "7za", "7zz", "unrar", "unar", "bsdtar")


class ExternalToolError(Exception):
    """外部工具缺失或执行失败。"""


def _find_in_tool_dir(name: str) -> str | None:
    tool_dir = os.environ.get("ZIPMATE_TOOL_DIR")
    if not tool_dir:
        return None
    base = Path(tool_dir)
    for candidate in (base / name, base / f"{name}.exe"):
        if candidate.is_file():
            return str(candidate)
    return None


def find_tool(name: str) -> str | None:
    """按环境变量 → 工具目录 → PATH → Windows 常见安装路径的顺序查找工具。"""
    override = os.environ.get(f"ZIPMATE_{name.upper()}")
    if override and Path(override).is_file():
        return override
    found = _find_in_tool_dir(name)
    if found:
        return found
    which = shutil.which(name)
    if which:
        return which
    if sys.platform == "win32":
        for candidate in WIN_TOOL_PATHS.get(name, ()):
            if Path(candidate).is_file():
                return candidate
    return None


def tool_status() -> dict[str, str | None]:
    """返回当前可用的 RAR 解压工具路径。"""
    extractor = None
    for name in EXTRACTOR_NAMES:
        path = find_tool(name)
        if path:
            extractor = path
            break
    return {"extractor": extractor}


def _run_tool(
    cmd: list[str],
    progress: ProgressCallback | None,
    parse_percent: bool = False,
) -> tuple[str, str]:
    """执行外部命令并实时回传进度百分比。"""
    if progress:
        progress(0.05, f"调用外部工具：{Path(cmd[0]).name}")

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        raise ExternalToolError(f"无法启动外部工具 {cmd[0]}：{exc}") from exc

    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    last_percent = 0

    # 使用线程同时读取 stdout/stderr，避免缓冲区满导致子进程阻塞
    import threading

    def read_stream(stream, bucket: list[str]) -> None:
        nonlocal last_percent
        for line in stream:
            bucket.append(line)
            if parse_percent and progress:
                m = re.search(r"\b(\d{1,3})\s*%", line)
                if m:
                    pct = int(m.group(1))
                    if pct >= last_percent and pct <= 100:
                        last_percent = pct
                        progress(0.05 + 0.90 * pct / 100, line.strip()[:120])

    t_out = threading.Thread(target=read_stream, args=(proc.stdout, stdout_lines), daemon=True)
    t_err = threading.Thread(target=read_stream, args=(proc.stderr, stderr_lines), daemon=True)
    t_out.start()
    t_err.start()
    code = proc.wait()
    t_out.join(timeout=5)
    t_err.join(timeout=5)

    out_text = "".join(stdout_lines)
    err_text = "".join(stderr_lines)
    combined = (out_text + "\n" + err_text).lower()

    if code != 0:
        if "password" in combined:
            raise ExternalToolError("密码错误，或该 RAR 压缩包使用了不支持的加密方式")
        if "not enough" in combined or "disk" in combined:
            raise ExternalToolError("磁盘空间不足或目标路径不可写")
        detail = (err_text.strip() or out_text.strip() or f"退出码 {code}")[-500:]
        raise ExternalToolError(f"外部工具执行失败：{detail}")

    if progress:
        progress(1.0, "外部工具处理完成")
    return out_text, err_text


def extract_rar(
    archive: Path | str,
    dest_dir: Path | str,
    password: str | None = None,
    progress: ProgressCallback | None = None,
) -> list[str]:
    """解压 RAR（含 RAR4/RAR5 与原生分卷），返回解压出的顶层项目名。"""
    src = Path(archive)
    dest = Path(dest_dir)
    if not src.exists():
        raise ExternalToolError(f"找不到 RAR 文件：{src}")
    dest.mkdir(parents=True, exist_ok=True)

    for name in EXTRACTOR_NAMES:
        tool = find_tool(name)
        if not tool:
            continue
        if name == "bsdtar" and password:
            continue  # bsdtar 不支持 RAR 密码
        if name in ("7z", "7za", "7zz"):
            cmd = [tool, "x", "-y", "-bsp1", f"-o{dest}"]
            if password:
                cmd.append(f"-p{password}")
            cmd.append(str(src))
            _run_tool(cmd, progress, parse_percent=True)
        elif name == "unrar":
            cmd = [tool, "x", "-o+", "-y"]
            if password:
                cmd.append(f"-p{password}")
            cmd.extend([str(src), str(dest) + os.sep])
            _run_tool(cmd, progress, parse_percent=False)
        elif name == "unar":
            cmd = [tool, "-f", "-o", str(dest)]
            if password:
                cmd.extend(["-p", password])
            cmd.append(str(src))
            _run_tool(cmd, progress, parse_percent=False)
        else:
            cmd = [tool, "-xf", str(src), "-C", str(dest)]
            _run_tool(cmd, progress, parse_percent=False)

        return sorted({p.name for p in dest.iterdir()})

    raise ExternalToolError(
        "未检测到可用的 RAR 解压工具。请安装 7-Zip、WinRAR 或 unar 后重试；"
        "Windows 建议安装 7-Zip（免费），macOS 可执行 brew install sevenzip。"
    )
