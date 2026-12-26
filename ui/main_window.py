# -*- coding: utf-8 -*-
"""ZipMate 主窗口：拖拽、设置、后台线程进度与右键菜单管理。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import FORMAT_SUFFIXES, compress, extract_archive, is_archive, tool_status
from core.splitter import merge_volumes
from core.registry import (
    RegistryError,
    install_context_menu,
    is_context_menu_installed,
    uninstall_context_menu,
)

STYLE = """
QMainWindow, QWidget { background: #F5F7FB; color: #1E293B; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; font-size: 13px; }
QFrame#card { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; }
QFrame#drop { background: #F8FAFF; border: 2px dashed #93B4F5; border-radius: 10px; }
QFrame#drop:hover { background: #EEF4FF; border-color: #2563EB; }
QLabel#title { font-size: 20px; font-weight: 700; color: #0F172A; }
QLabel#subtitle { color: #64748B; font-size: 12px; }
QLabel#section { font-weight: 600; color: #334155; }
QLabel#hint_ok { color: #15803D; font-size: 12px; }
QLabel#hint_warn { color: #B45309; font-size: 12px; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; padding: 9px 22px; color: #64748B; font-weight: 600; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #2563EB; border-bottom-color: #2563EB; }
QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 7px; padding: 7px 14px; color: #1E293B; }
QPushButton:hover { background: #F1F5F9; border-color: #94A3B8; }
QPushButton:disabled { color: #94A3B8; background: #F8FAFC; }
QPushButton#primary { background: #2563EB; border: 1px solid #2563EB; color: #FFFFFF; font-weight: 600; padding: 10px 18px; }
QPushButton#primary:hover { background: #1D4ED8; }
QPushButton#primary:disabled { background: #93C5FD; border-color: #93C5FD; }
QLineEdit, QComboBox, QListWidget, QTextEdit { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 7px; padding: 6px 8px; selection-background-color: #BFDBFE; }
QLineEdit:focus, QComboBox:focus, QListWidget:focus { border-color: #2563EB; }
QProgressBar { background: #E2E8F0; border: none; border-radius: 6px; height: 10px; text-align: center; }
QProgressBar::chunk { background: #2563EB; border-radius: 6px; }
QListWidget::item { padding: 5px 6px; border-bottom: 1px solid #F1F5F9; }
QScrollArea { background: transparent; border: none; }
QSplitter::handle { background: transparent; height: 8px; }
QSplitter::handle:hover { background: #BFDBFE; border-radius: 4px; }
"""


class Worker(QThread):
    """在后台线程执行耗时压缩/解压任务，通过信号回传进度。"""

    progressed = Signal(float, str)
    succeeded = Signal(object, str)
    failed = Signal(str)

    def __init__(self, fn: Callable, *args, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def _progress(self, value: float, note: str) -> None:
        self.progressed.emit(value, note)

    def run(self) -> None:
        try:
            result = self._fn(*self._args, progress=self._progress, **self._kwargs)
            self.succeeded.emit(result, "操作完成")
        except Exception as exc:  # noqa: BLE001 - 统一呈现在界面上
            self.failed.emit(str(exc))


class DropArea(QFrame):
    """支持拖拽文件/文件夹的放置区域。"""

    def __init__(self, parent: QWidget | None = None, multi: bool = True):
        super().__init__(parent)
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.multi = multi
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        self.hint = QLabel("把文件或文件夹拖到这里，或点击下方按钮添加")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #475569; padding: 4px;")
        layout.addWidget(self.hint)
        self.list = QListWidget()
        self.list.setMinimumHeight(40)
        self.list.setMaximumHeight(110)
        self.list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.list.setSelectionMode(QListWidget.ExtendedSelection if multi else QListWidget.SingleSelection)
        layout.addWidget(self.list)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.toLocalFile()]
        if not paths:
            return
        if not self.multi:
            paths = paths[:1]
        self.set_paths(paths)
        event.acceptProposedAction()

    def set_paths(self, paths: list[Path]) -> None:
        self.list.clear()
        for p in paths:
            self.list.addItem(str(p))

    def paths(self) -> list[Path]:
        return [Path(self.list.item(i).text()) for i in range(self.list.count())]


class MainWindow(QMainWindow):
    def __init__(self, initial_path: str | None = None):
        super().__init__()
        self.setWindowTitle("ZipMate · 压缩解压缩")
        self.resize(820, 680)
        self.setMinimumSize(400, 300)
        self.setStyleSheet(STYLE)
        self._worker: Worker | None = None
        self._build_ui()
        if initial_path:
            self._apply_context_path(initial_path)

    # ---------- 界面构建 ----------
    @staticmethod
    def _scrollable(widget: QWidget) -> QScrollArea:
        """把页签内容包进可滚动区域，窗口缩小时由滚动条承接而不撑大最小高度。"""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setMinimumHeight(50)
        area.setWidget(widget)
        return area

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(22, 18, 22, 16)
        main.setSpacing(12)

        header = QVBoxLayout()
        header.setSpacing(2)
        self.title = QLabel("ZipMate 压缩解压缩")
        self.title.setObjectName("title")
        subtitle = QLabel("ZIP 压缩 · 多格式解压（含 RAR）· AES-256 加密 · 分卷 · 拖拽操作")
        subtitle.setObjectName("subtitle")
        header.addWidget(self.title)
        header.addWidget(subtitle)
        main.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.tab_compress = QWidget()
        self.tab_extract = QWidget()
        self.tab_merge = QWidget()
        self.tabs.addTab(self._scrollable(self.tab_compress), "压缩")
        self.tabs.addTab(self._scrollable(self.tab_extract), "解压")
        self.tabs.addTab(self._scrollable(self.tab_merge), "合并分卷")

        self._build_compress_tab()
        self._build_extract_tab()
        self._build_merge_tab()

        # 进度与日志：与上方标签页放入垂直分隔器，可自由拖动调整上下区域
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumHeight(56)
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 10, 14, 10)
        card_layout.setSpacing(6)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(10)
        self.progress.setValue(0)
        self.status = QLabel("就绪")
        self.status.setStyleSheet("color: #64748B;")
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(24)
        self.log.setPlaceholderText("操作日志将显示在这里")
        card_layout.addWidget(self.progress)
        card_layout.addWidget(self.status)
        card_layout.addWidget(self.log, stretch=1)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setHandleWidth(8)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.tabs)
        self.splitter.addWidget(card)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, True)
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([430, 130])
        main.addWidget(self.splitter, stretch=1)

        # 底部操作栏
        footer = QHBoxLayout()
        footer.addStretch()
        self.btn_menu = QPushButton("安装右键菜单")
        self.btn_menu.clicked.connect(self._toggle_context_menu)
        self._refresh_menu_button()
        footer.addWidget(self.btn_menu)
        self.btn_run = QPushButton("开始压缩")
        self.btn_run.setObjectName("primary")
        self.btn_run.clicked.connect(self._start)
        footer.addWidget(self.btn_run)
        main.addLayout(footer)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._refresh_tool_hints()

    def _refresh_tool_hints(self) -> None:
        """根据本机可用的外部工具，显示 RAR 解压支持状态。"""
        status = tool_status()
        if status["extractor"]:
            self.lbl_extract_hint.setText(f"RAR 解压工具：{Path(status['extractor']).name}（支持 RAR4 / RAR5）")
            self.lbl_extract_hint.setObjectName("hint_ok")
        else:
            self.lbl_extract_hint.setText("解压 RAR 需安装 7-Zip、WinRAR 或 unar（Windows 建议免费 7-Zip）")
            self.lbl_extract_hint.setObjectName("hint_warn")
        self.lbl_extract_hint.style().unpolish(self.lbl_extract_hint)
        self.lbl_extract_hint.style().polish(self.lbl_extract_hint)

    def _file_row(self, drop: DropArea) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        b_files = QPushButton("添加文件")
        b_files.clicked.connect(lambda: self._pick_files(drop, False))
        b_dirs = QPushButton("添加文件夹")
        b_dirs.clicked.connect(lambda: self._pick_files(drop, True))
        b_clear = QPushButton("清空")
        b_clear.clicked.connect(lambda: drop.list.clear())
        row.addWidget(b_files)
        row.addWidget(b_dirs)
        row.addWidget(b_clear)
        row.addStretch()
        return row

    def _build_compress_tab(self) -> None:
        layout = QVBoxLayout(self.tab_compress)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(10)
        self.drop_compress = DropArea(multi=True)
        layout.addWidget(self.drop_compress)
        layout.addLayout(self._file_row(self.drop_compress))

        grid = QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(QLabel("压缩格式"), 0, 0)
        self.cmb_fmt = QComboBox()
        self.cmb_fmt.addItems(["ZIP (.zip)"])
        self.cmb_fmt.setEnabled(False)  # 压缩固定使用 ZIP，解压页支持多格式
        grid.addWidget(self.cmb_fmt, 0, 1)
        grid.addWidget(QLabel("压缩级别"), 0, 2)
        self.cmb_level = QComboBox()
        self.cmb_level.addItems([str(i) for i in range(1, 10)])
        self.cmb_level.setCurrentText("6")
        grid.addWidget(self.cmb_level, 0, 3)

        grid.addWidget(QLabel("密码（可选）"), 1, 0)
        self.edit_pwd = QLineEdit()
        self.edit_pwd.setEchoMode(QLineEdit.Password)
        self.edit_pwd.setPlaceholderText("可选，ZIP AES-256 加密")
        grid.addWidget(self.edit_pwd, 1, 1)
        self.chk_show_pwd = QCheckBox("显示")
        self.chk_show_pwd.toggled.connect(
            lambda on: self.edit_pwd.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        grid.addWidget(self.chk_show_pwd, 1, 2)

        grid.addWidget(QLabel("分卷大小"), 2, 0)
        self.cmb_volume = QComboBox()
        self.cmb_volume.addItems(["不分卷", "1 MB", "10 MB", "50 MB", "100 MB", "500 MB", "自定义…"])
        grid.addWidget(self.cmb_volume, 2, 1)
        layout.addLayout(grid)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("输出文件"))
        self.edit_out_compress = QLineEdit()
        self.edit_out_compress.setPlaceholderText("留空则保存在源文件所在目录")
        out_row.addWidget(self.edit_out_compress)
        b_out = QPushButton("浏览…")
        b_out.clicked.connect(self._pick_compress_output)
        out_row.addWidget(b_out)
        layout.addLayout(out_row)
        layout.addStretch()

    def _build_extract_tab(self) -> None:
        layout = QVBoxLayout(self.tab_extract)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(10)
        self.drop_extract = DropArea(multi=False)
        layout.addWidget(self.drop_extract)
        layout.addLayout(self._file_row(self.drop_extract))

        grid = QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(QLabel("解压密码"), 0, 0)
        self.edit_pwd_extract = QLineEdit()
        self.edit_pwd_extract.setEchoMode(QLineEdit.Password)
        self.edit_pwd_extract.setPlaceholderText("无密码留空；支持 AES-256、ZipCrypto 与 RAR 密码")
        grid.addWidget(self.edit_pwd_extract, 0, 1)
        self.chk_show_pwd_extract = QCheckBox("显示")
        self.chk_show_pwd_extract.toggled.connect(
            lambda on: self.edit_pwd_extract.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        grid.addWidget(self.chk_show_pwd_extract, 0, 2)
        layout.addLayout(grid)

        self.lbl_extract_hint = QLabel("")
        self.lbl_extract_hint.setWordWrap(True)
        layout.addWidget(self.lbl_extract_hint)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("目标目录"))
        self.edit_out_extract = QLineEdit()
        self.edit_out_extract.setPlaceholderText("留空则解压到压缩包所在目录")
        out_row.addWidget(self.edit_out_extract)
        b_out = QPushButton("浏览…")
        b_out.clicked.connect(self._pick_dir(self.edit_out_extract))
        out_row.addWidget(b_out)
        layout.addLayout(out_row)
        layout.addStretch()

    def _build_merge_tab(self) -> None:
        layout = QVBoxLayout(self.tab_merge)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(10)
        self.drop_merge = DropArea(multi=False)
        layout.addWidget(self.drop_merge)
        layout.addLayout(self._file_row(self.drop_merge))

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("输出文件"))
        self.edit_out_merge = QLineEdit()
        self.edit_out_merge.setPlaceholderText("留空则自动去除 .001 后缀")
        out_row.addWidget(self.edit_out_merge)
        b_out = QPushButton("浏览…")
        b_out.clicked.connect(self._pick_merge_output)
        out_row.addWidget(b_out)
        layout.addLayout(out_row)
        hint = QLabel("选择任意一卷（如 xxx.zip.001），自动按序收集并合并同目录全部分卷。")
        hint.setStyleSheet("color: #64748B;")
        layout.addWidget(hint)
        layout.addStretch()

    # ---------- 交互逻辑 ----------
    def _on_tab_changed(self, index: int) -> None:
        labels = ["开始压缩", "开始解压", "开始合并"]
        self.btn_run.setText(labels[index] if 0 <= index < len(labels) else "开始")

    def _pick_files(self, drop: DropArea, directory: bool) -> None:
        if directory:
            path = QFileDialog.getExistingDirectory(self, "选择文件夹")
            paths = [Path(path)] if path else []
        else:
            selected, _ = QFileDialog.getOpenFileNames(self, "选择文件")
            paths = [Path(p) for p in selected]
        if paths:
            drop.set_paths(paths if drop.multi else paths[:1])

    def _pick_dir(self, target: QLineEdit) -> Callable:
        def inner() -> None:
            path = QFileDialog.getExistingDirectory(self, "选择目标目录")
            if path:
                target.setText(path)
        return inner

    def _pick_compress_output(self) -> None:
        fmt = self._current_fmt()
        suffix = FORMAT_SUFFIXES[fmt]
        path, _ = QFileDialog.getSaveFileName(self, "保存压缩包", "", f"压缩包 (*{suffix})")
        if path:
            self.edit_out_compress.setText(path)

    def _pick_merge_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "合并输出", "", "全部文件 (*)")
        if path:
            self.edit_out_merge.setText(path)

    def _current_fmt(self) -> str:
        return "zip"

    def _log(self, text: str) -> None:
        self.log.append(text)

    def _append_log(self, _value: float, note: str) -> None:
        # 进度回调逐文件触发，仅在状态栏显示当前文件，避免刷屏
        self.status.setText(f"处理中：{note}")

    def _set_busy(self, busy: bool) -> None:
        self.btn_run.setEnabled(not busy)
        self.tabs.setEnabled(not busy)
        self.btn_menu.setEnabled(not busy)
        if busy:
            self.progress.setValue(0)

    def _start(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        tab = self.tabs.currentIndex()
        try:
            if tab == 0:
                self._start_compress()
            elif tab == 1:
                self._start_extract()
            else:
                self._start_merge()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "无法开始", str(exc))

    def _start_compress(self) -> None:
        sources = self.drop_compress.paths()
        if not sources:
            raise ValueError("请先添加要压缩的文件或文件夹")
        fmt = self._current_fmt()
        password = self.edit_pwd.text() or None
        if password and fmt not in ("zip", "rar"):
            reply = QMessageBox.question(
                self,
                "格式不支持加密",
                "TAR / TAR.GZ / TAR.BZ2 不支持密码加密。是否自动改用 ZIP（AES-256）格式？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            self.cmb_fmt.setCurrentIndex(0)
            fmt = "zip"
        volume_text = self.cmb_volume.currentText()
        volume_mb = None
        if volume_text == "自定义…":
            value, ok = QInputDialog.getDouble(self, "分卷大小", "每卷大小（MB）：", 100, 0.01, 4096, 2)
            if not ok:
                return
            volume_mb = value
        elif volume_text != "不分卷":
            volume_mb = float(volume_text.split()[0])

        output = self.edit_out_compress.text().strip()
        if not output:
            base = sources[0].parent
            stem = sources[0].stem if len(sources) == 1 and sources[0].is_file() else sources[0].name
            output = str(base / (stem + FORMAT_SUFFIXES[fmt]))

        self._log(f"[压缩] {len(sources)} 项 → {output}（{fmt}，分卷={volume_mb or '无'}）")
        self._run_worker(
            compress,
            sources,
            output,
            fmt=fmt,
            password=password,
            compresslevel=int(self.cmb_level.currentText()),
            volume_mb=volume_mb,
        )

    def _start_extract(self) -> None:
        paths = self.drop_extract.paths()
        if not paths:
            raise ValueError("请先选择要解压的压缩包")
        archive = paths[0]
        if not is_archive(archive):
            raise ValueError(f"不支持的压缩包格式：{archive.name}")
        dest = self.edit_out_extract.text().strip()
        if not dest:
            import re
            m = re.match(r"^(.+)\.\d{3}$", archive.name)
            part = re.match(r"^(.+)\.part\d+\.rar$", archive.name, re.IGNORECASE)
            stem = Path(part.group(1)).stem if part else (Path(m.group(1)).stem if m else archive.stem)
            dest = str(archive.parent / stem)
        self._log(f"[解压] {archive.name} → {dest}")
        self._run_worker(
            extract_archive,
            archive,
            dest,
            password=self.edit_pwd_extract.text() or None,
        )

    def _start_merge(self) -> None:
        paths = self.drop_merge.paths()
        if not paths:
            raise ValueError("请先选择任一分卷文件")
        output = self.edit_out_merge.text().strip() or None
        self._log(f"[合并] {paths[0].name}")
        self._run_worker(merge_volumes, paths[0], output)

    def _run_worker(self, fn: Callable, *args, **kwargs) -> None:
        self._set_busy(True)
        self.status.setText("准备中…")
        worker = Worker(fn, *args, **kwargs)
        self._worker = worker
        worker.progressed.connect(self._on_progress)
        worker.succeeded.connect(self._on_success)
        worker.failed.connect(self._on_failure)
        worker.start()

    def _on_progress(self, value: float, note: str) -> None:
        self.progress.setValue(int(value * 100))
        self.status.setText(f"处理中：{note}")

    def _on_success(self, result: object, _msg: str) -> None:
        self._set_busy(False)
        self.progress.setValue(100)
        if isinstance(result, (list, tuple)):
            files = [Path(p) for p in result]
            text = "\n".join(str(p) for p in files)
            count = len(files)
        else:
            text = str(result)
            count = 1
        self._log(f"[完成] {text}")
        self.status.setText(f"操作完成，共 {count} 个输出文件")
        reply = QMessageBox.information(
            self, "操作完成", f"已完成：\n{text}", QMessageBox.Ok, QMessageBox.Open
        )
        if reply == QMessageBox.Open:
            first = Path(result[0]) if isinstance(result, (list, tuple)) and result else Path(text)
            folder = first if first.is_dir() else first.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _on_failure(self, message: str) -> None:
        self._set_busy(False)
        self.status.setText("操作失败")
        self._log(f"[失败] {message}")
        QMessageBox.critical(self, "操作失败", message)

    def _apply_context_path(self, raw: str) -> None:
        """处理 Windows 右键菜单传入的路径。"""
        path = Path(raw)
        if is_archive(path):
            self.tabs.setCurrentIndex(1)
            self.drop_extract.set_paths([path])
            self.status.setText(f"已载入压缩包：{path.name}，点击「开始解压」")
        else:
            self.tabs.setCurrentIndex(0)
            self.drop_compress.set_paths([path])
            self.status.setText(f"已载入：{path.name}，点击「开始压缩」")

    def _refresh_menu_button(self) -> None:
        if sys.platform != "win32":
            self.btn_menu.setEnabled(False)
            self.btn_menu.setText("右键菜单（仅 Windows）")
            self.btn_menu.setToolTip("右键菜单集成仅支持 Windows 系统")
        else:
            installed = is_context_menu_installed()
            self.btn_menu.setText("卸载右键菜单" if installed else "安装右键菜单")
            self.btn_menu.setToolTip("写入当前用户注册表，无需管理员权限")

    def _toggle_context_menu(self) -> None:
        try:
            if is_context_menu_installed():
                uninstall_context_menu()
                QMessageBox.information(self, "右键菜单", "已卸载 ZipMate 右键菜单")
            else:
                install_context_menu()
                QMessageBox.information(self, "右键菜单", "已安装 ZipMate 右键菜单")
        except RegistryError as exc:
            QMessageBox.warning(self, "右键菜单", str(exc))
        self._refresh_menu_button()
