"""AutoService Manager — единое нативное десктопное приложение (PySide6 + FastAPI).

Встраивает весь интерфейс (все 5 разделов, графики, тёмная тема, МАИ, прайс-лист
и Google Gemini ИИ-поддержка) в нативное окно Windows без браузера и адресной строки.
Бэкенд автоматически запускается на свободном локальном порту и корректно
останавливается при закрытии окна.
"""

import os
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request

import uvicorn
from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
)

import main as backend_app
from services.db import get_logger, install_excepthook

BASE_DIR = Path(__file__).resolve().parent
PROFILE_DIR = BASE_DIR / ".app_profile"
logger = get_logger("desktop")
_DEVNULL_STREAMS = []


def _ensure_stdio() -> None:
    """Under pythonw.exe on Windows sys.stdout and sys.stderr are None."""
    if sys.stdout is None:
        stream = open(os.devnull, "w", encoding="utf-8")
        _DEVNULL_STREAMS.append(stream)
        sys.stdout = stream
    if sys.stderr is None:
        stream = open(os.devnull, "w", encoding="utf-8")
        _DEVNULL_STREAMS.append(stream)
        sys.stderr = stream


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def make_app_icon() -> QIcon:
    size = 64
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#d97706"))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(2, 2, size - 4, size - 4, 14, 14)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI", 22, QFont.Bold)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignCenter, "AS")
    painter.end()
    return QIcon(pix)


class EmbeddedServer:
    def __init__(self, port: int):
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(
            backend_app.app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            log_config=None,
            use_colors=False,
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start_and_wait(self, timeout: float = 10.0) -> None:
        self.thread.start()
        deadline = time.monotonic() + timeout
        probe_url = f"{self.url}/api/orders"
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(probe_url, timeout=1.0) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError(f"Встроенный сервер не ответил по адресу {probe_url} за {timeout} с")

    def stop(self) -> None:
        self.server.should_exit = True
        if self.thread.is_alive():
            self.thread.join(timeout=3.0)


class AutoServiceDesktopWindow(QMainWindow):
    def __init__(self, server: EmbeddedServer):
        super().__init__()
        self.embedded_server = server

        self.setWindowTitle("AutoService Manager — СТО и СППР")
        self.setWindowIcon(make_app_icon())
        self.resize(1420, 880)
        self.setMinimumSize(1024, 680)
        self.setStyleSheet("QMainWindow { background-color: #1a1f28; }")

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile("AutoServiceManager", self)
        self.profile.setPersistentStoragePath(str(PROFILE_DIR / "storage"))
        self.profile.setCachePath(str(PROFILE_DIR / "cache"))
        base_ua = self.profile.httpUserAgent() or ""
        if "AutoServiceDesktop" not in base_ua:
            self.profile.setHttpUserAgent(f"{base_ua} AutoServiceDesktop")
        self.profile.downloadRequested.connect(self._handle_download)

        self.page = QWebEnginePage(self.profile, self)
        self._pending_pdf_path = None
        if hasattr(self.page, "pdfPrintingFinished"):
            self.page.pdfPrintingFinished.connect(self._on_pdf_finished)
        if hasattr(self.page, "printRequested"):
            self.page.printRequested.connect(self._handle_print_to_pdf)

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setContextMenuPolicy(Qt.DefaultContextMenu)
        self.setCentralWidget(self.view)

        # Convenient desktop shortcuts
        reload_sc = QShortcut(QKeySequence("F5"), self)
        reload_sc.activated.connect(self.view.reload)

        fs_sc = QShortcut(QKeySequence("F11"), self)
        fs_sc.activated.connect(self._toggle_fullscreen)

        self.view.setUrl(QUrl(f"{self.embedded_server.url}/"))

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _handle_download(self, download) -> None:
        suggested = download.suggestedFileName() or "autoservice_export.csv"
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить файл",
            str(Path.home() / "Downloads" / suggested),
            "Все файлы (*.*);;CSV (*.csv)",
        )
        if not target_path:
            download.cancel()
            return
        target = Path(target_path)
        download.setDownloadDirectory(str(target.parent))
        download.setDownloadFileName(target.name)
        download.accept()

    def _on_pdf_finished(self, file_path: str, success: bool) -> None:
        target = self._pending_pdf_path or file_path
        self._pending_pdf_path = None
        if success:
            QMessageBox.information(self, "PDF сохранён", f"Документ успешно сохранён:\n{target}")
        else:
            logger.warning("PDF export failed: %s", target)
            QMessageBox.warning(self, "Ошибка печати", "Не удалось сформировать PDF-файл.")

    def _handle_print_to_pdf(self) -> None:
        default_name = f"autoservice_document_{time.strftime('%Y%m%d_%H%M%S')}.pdf"
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить печатную форму в PDF",
            str(Path.home() / "Downloads" / default_name),
            "PDF Files (*.pdf)",
        )
        if not target_path:
            return
        self._pending_pdf_path = target_path
        self.page.printToPdf(target_path)

    def closeEvent(self, event) -> None:
        try:
            self.embedded_server.stop()
        finally:
            super().closeEvent(event)


def run() -> int:
    _ensure_stdio()
    install_excepthook("desktop")
    app = QApplication(sys.argv)
    app.setApplicationName("AutoService Manager")
    app.setWindowIcon(make_app_icon())

    try:
        port = find_free_port()
        server = EmbeddedServer(port)
        server.start_and_wait(timeout=12.0)
    except Exception as exc:
        logger.exception("Desktop startup failed")
        QMessageBox.critical(None, "Ошибка запуска", str(exc))
        return 1

    window = AutoServiceDesktopWindow(server)
    window.show()
    exit_code = app.exec()
    server.stop()
    return exit_code


if __name__ == "__main__":
    sys.exit(run())
