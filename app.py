# -*- coding: utf-8 -*-
"""ZipMate 主入口：图形界面 + 命令行 + Windows 右键菜单回调。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 保证以脚本方式直接运行时也能导入 core / ui
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import ArchiveError, compress, extract_archive
from core.registry import RegistryError, install_context_menu, uninstall_context_menu
from core.splitter import merge_volumes


def _cli_progress(value: float, note: str) -> None:
    print(f"\r{int(value * 100):3d}%  {note[:70]:<70}", end="", flush=True)


def _print_result(result: object) -> None:
    print()
    if isinstance(result, (list, tuple)):
        for p in result:
            print(f"输出：{p}")
    else:
        print(f"输出：{result}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ZipMate",
        description="ZipMate 压缩解压缩小软件（无参数启动图形界面）",
    )
    parser.add_argument("--context", metavar="PATH", help="Windows 右键菜单回调：载入路径并打开界面")
    parser.add_argument("--compress", nargs="+", metavar="PATH", help="命令行压缩：一个或多个文件/文件夹")
    parser.add_argument("--extract", metavar="ARCHIVE", help="命令行解压：压缩包或分卷首卷")
    parser.add_argument("--merge", metavar="VOLUME", help="命令行合并分卷：任一分卷路径")
    parser.add_argument("--out", metavar="PATH", help="输出文件或目标目录")
    parser.add_argument("--fmt", default="zip", choices=["zip"], help="压缩格式（固定 ZIP）")
    parser.add_argument("--password", default=None, help="密码（ZIP AES-256 加密）")
    parser.add_argument("--tools", action="store_true", help="显示本机 RAR 解压工具探测结果")
    parser.add_argument("--level", type=int, default=6, help="压缩级别 0~9，默认 6")
    parser.add_argument("--volume-mb", type=float, default=None, help="分卷大小（MB）")
    parser.add_argument("--install-menu", action="store_true", help="安装 Windows 右键菜单")
    parser.add_argument("--uninstall-menu", action="store_true", help="卸载 Windows 右键菜单")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.tools:
            from core import tool_status
            status = tool_status()
            print(f"RAR 解压工具 (7-Zip/unrar/unar): {status['extractor'] or '未检测到'}")
            return 0
        if args.install_menu:
            install_context_menu()
            print("已安装 ZipMate 右键菜单")
            return 0
        if args.uninstall_menu:
            uninstall_context_menu()
            print("已卸载 ZipMate 右键菜单")
            return 0
        if args.compress:
            out = args.out or str(Path(args.compress[0]).parent / Path(args.compress[0]).stem)
            result = compress(
                args.compress,
                out,
                fmt=args.fmt,
                password=args.password,
                compresslevel=args.level,
                volume_mb=args.volume_mb,
                progress=_cli_progress,
            )
            _print_result(result)
            return 0
        if args.extract:
            out = args.out or str(Path(args.extract).parent / Path(args.extract).stem)
            result = extract_archive(args.extract, out, password=args.password, progress=_cli_progress)
            _print_result(result)
            return 0
        if args.merge:
            result = merge_volumes(args.merge, args.out, progress=_cli_progress)
            _print_result(result)
            return 0
    except (ArchiveError, RegistryError, ValueError, OSError) as exc:
        print(f"\n错误：{exc}", file=sys.stderr)
        return 1

    # 默认启动图形界面
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("ZipMate")
    window = MainWindow(initial_path=args.context)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
