# -*- coding: utf-8 -*-
"""图形界面后台任务链路测试（offscreen 无头模式）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_gui_compress_and_extract_worker(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: QMessageBox.Ok)

    src = tmp_path / "资料.txt"
    src.write_text("GUI 线程测试内容", encoding="utf-8")
    window = MainWindow()
    window.show()

    def wait_done() -> None:
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        window._worker.finished.connect(loop.quit)
        timer.start(8000)
        loop.exec()

    # 压缩页：填路径并点击开始
    out_zip = tmp_path / "gui.zip"
    window.drop_compress.set_paths([src])
    window.edit_out_compress.setText(str(out_zip))
    window.cmb_fmt.setCurrentIndex(0)
    window.btn_run.click()
    wait_done()
    assert out_zip.exists()
    assert window.progress.value() == 100
    assert "[完成]" in window.log.toPlainText()

    # 解压页：拖入压缩包并点击开始
    dest = tmp_path / "gui_out"
    window.tabs.setCurrentIndex(1)
    window.drop_extract.set_paths([out_zip])
    window.edit_out_extract.setText(str(dest))
    window.btn_run.click()
    wait_done()
    assert (dest / "资料.txt").read_text(encoding="utf-8") == "GUI 线程测试内容"
    window.close()


def test_window_vertical_resize_and_splitter(qapp) -> None:
    """窗口可缩至较小高度，且上下分区可通过分隔器调整。"""
    window = MainWindow()
    window.show()
    qapp.processEvents()
    assert window.minimumHeight() <= 300

    window.resize(420, 320)
    qapp.processEvents()
    before = window.splitter.sizes()
    window.splitter.setSizes([160, 90])
    qapp.processEvents()
    after = window.splitter.sizes()
    assert after != before
    assert window.cmb_fmt.count() == 1  # 压缩格式固定 ZIP
    window.close()
