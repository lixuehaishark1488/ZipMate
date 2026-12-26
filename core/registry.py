# -*- coding: utf-8 -*-
"""Windows 资源管理器右键菜单集成（写入 HKCU，无需管理员权限）。"""

from __future__ import annotations

import sys
from pathlib import Path

MENU_TITLE = "使用 ZipMate 压缩 / 解压"
SHELL_KEYS = (
    r"Software\Classes\*\shell\ZipMate",          # 任意文件
    r"Software\Classes\Directory\shell\ZipMate",  # 文件夹
)


class RegistryError(Exception):
    """右键菜单操作失败。"""


def _check_windows() -> None:
    if sys.platform != "win32":
        raise RegistryError("右键菜单集成仅支持 Windows 系统")


def _exe_path(exe: str | Path | None = None) -> Path:
    if exe:
        return Path(exe)
    if getattr(sys, "frozen", False):  # PyInstaller 打包后的 exe
        return Path(sys.executable)
    raise RegistryError("未打包为 exe 时无法注册右键菜单，请先运行 Windows 打包脚本")


def install_context_menu(exe: str | Path | None = None) -> None:
    """安装「使用 ZipMate 压缩 / 解压」右键菜单。"""
    _check_windows()
    import winreg  # type: ignore[import-not-found]

    exe_path = _exe_path(exe)
    if not exe_path.is_file():
        raise RegistryError(f"找不到可执行程序：{exe_path}")
    command = f'"{exe_path}" --context "%1"'

    for key_path in SHELL_KEYS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, MENU_TITLE)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, str(exe_path))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path + r"\command") as cmd:
            winreg.SetValueEx(cmd, "", 0, winreg.REG_SZ, command)


def uninstall_context_menu() -> None:
    """卸载右键菜单。"""
    _check_windows()
    import winreg  # type: ignore[import-not-found]

    for key_path in SHELL_KEYS:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path + r"\command")
        except FileNotFoundError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
        except FileNotFoundError:
            pass


def is_context_menu_installed() -> bool:
    """检查右键菜单是否已安装。"""
    if sys.platform != "win32":
        return False
    import winreg  # type: ignore[import-not-found]

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_KEYS[0] + r"\command"):
            return True
    except FileNotFoundError:
        return False
