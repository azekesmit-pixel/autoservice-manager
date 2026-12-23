import html as html_lib
import re
import sys
from datetime import datetime

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from expert_engine import (
    ALTERNATIVES,
    CRITERIA,
    CRIT_ORDER,
    DEFAULT_SCORES,
    GEMINI_MODELS,
    WEIGHT_PRESETS,
    apply_evaluation_to_order,
    clear_support_messages,
    compute_ahp_weights,
    delete_evaluation,
    evaluate_alternatives,
    generate_support_reply,
    get_ai_config,
    get_db_fingerprint,
    get_evaluation,
    get_history,
    get_rules_config,
    init_db,
    list_orders,
    list_support_messages,
    test_gemini_connection,
    update_ai_config,
    update_rules_config,
)

FIGMA_QSS = """
QMainWindow, QWidget#MainBg {
    background-color: #f4f5f7;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    color: #0f172a;
}

/* Left Sidebar */
QFrame#Sidebar {
    background-color: #1a1f28;
    border-right: 1px solid #11141a;
}
QLabel#BrandTitle {
    color: #ffffff;
    font-size: 14px;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #64748b;
    font-size: 11px;
}
QLabel#LogoBadge {
    background-color: #d97706;
    color: #ffffff;
    font-weight: 700;
    font-size: 14px;
    border-radius: 6px;
}
QLabel#NavSection {
    color: #64748b;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QPushButton[class="NavBtn"] {
    background-color: transparent;
    color: #94a3b8;
    text-align: left;
    padding: 8px 12px;
    border-radius: 6px;
    border: 1px solid transparent;
    font-size: 13px;
}
QPushButton[class="NavBtn"]:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #f1f5f9;
}
QPushButton[class="NavBtnActive"] {
    background-color: #232934;
    color: #ffffff;
    text-align: left;
    padding: 8px 12px;
    border-radius: 6px;
    border: 1px solid #d97706;
    font-size: 13px;
    font-weight: 600;
}
QFrame#ShiftCard {
    background-color: #232934;
    border-radius: 6px;
}
QLabel#UserAvatar {
    background-color: #2f3644;
    color: #e2e8f0;
    border-radius: 6px;
    font-weight: 600;
    font-size: 12px;
}

/* Top Header Bar */
QFrame#TopBar {
    background-color: #1a1f28;
    border-bottom: 1px solid #11141a;
}
QLabel#TopBreadcrumbMuted {
    color: #94a3b8;
    font-size: 12px;
}
QLabel#TopBreadcrumbActive {
    color: #f1f5f9;
    font-size: 12px;
    font-weight: 600;
}
QLabel#TopDate {
    color: #cbd5e1;
    font-size: 12px;
}

/* Content Area */
QLabel#PageTitle {
    color: #0f172a;
    font-size: 19px;
    font-weight: 700;
}
QLabel#PageSub {
    color: #64748b;
    font-size: 12px;
}

/* Summary Strip */
QFrame#SummaryStrip {
    background-color: #eaecf0;
    border-radius: 6px;
}
QLabel[class="StripText"] {
    color: #334155;
    font-size: 12px;
    font-weight: 500;
}

/* Cards */
QFrame[class="Card"] {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}
QLabel[class="CardTitle"] {
    color: #0f172a;
    font-size: 13px;
    font-weight: 700;
}
QLabel[class="FieldLabel"] {
    color: #64748b;
    font-size: 11px;
    font-weight: 500;
}

/* Inputs & Controls */
QSpinBox, QComboBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
    color: #0f172a;
    min-height: 20px;
}
QSpinBox:focus, QComboBox:focus {
    border: 1px solid #d97706;
}

/* Buttons */
QPushButton#PrimaryBtn {
    background-color: #d97706;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #b45309;
}
QPushButton#SecondaryBtn {
    background-color: #ffffff;
    color: #334155;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #f8fafc;
}
QPushButton#SecondaryBtn:disabled {
    color: #94a3b8;
    background-color: #f1f5f9;
}
QPushButton#DangerBtn {
    background-color: #ffffff;
    color: #b91c1c;
    border: 1px solid #fecaca;
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#DangerBtn:hover {
    background-color: #fef2f2;
}

/* Tables */
QTableWidget {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    gridline-color: #f1f5f9;
    font-size: 12px;
    color: #0f172a;
    selection-background-color: #f6efe4;
    selection-color: #0f172a;
}
QHeaderView::section {
    background-color: #f8f9fb;
    color: #64748b;
    font-size: 11px;
    font-weight: 600;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #e2e8f0;
}
QTableWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid #f1f5f9;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background: #f8f9fb;
    color: #64748b;
    border: 1px solid #e2e8f0;
    padding: 7px 14px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 4px;
    font-size: 12px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background: #ffffff;
    color: #d97706;
    font-weight: 600;
    border-bottom-color: #ffffff;
}

/* Recommendation Box */
QTextEdit#RecOutput {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 10px;
    font-size: 12px;
    color: #1e293b;
}

/* Score ProgressBar */
QProgressBar {
    border: 1px solid #e2e8f0;
    border-radius: 4px;
    background-color: #f1f5f9;
    text-align: center;
    font-size: 10px;
    font-weight: 600;
    color: #0f172a;
    height: 16px;
}
QProgressBar::chunk {
    background-color: #94a3b8;
    border-radius: 3px;
}
QProgressBar[recommended="true"]::chunk {
    background-color: #d97706;
}
"""


class SupportWorker(QThread):
    finished_signal = Signal(dict)
    error_signal = Signal(str)

    def __init__(self, message: str, role: str = "admin", parent=None):
        super().__init__(parent)
        self.message = message
        self.role = role

    def run(self):
        try:
            res = generate_support_reply(self.message, current_role=self.role, scope=self.role)
            self.finished_signal.emit(res)
        except Exception as exc:
            self.error_signal.emit(str(exc))


class AiConfigDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки Google Gemini AI")
        self.resize(520, 400)
        self.setStyleSheet(FIGMA_QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Google Gemini API — Настройки ИИ")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        hint = QLabel(
            "Бесплатный ключ можно получить в Google AI Studio (aistudio.google.com/apikey). "
            "Ключ сохраняется локально в базе SQLite."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#475569;font-size:11px;")
        layout.addWidget(hint)

        cfg = get_ai_config(mask_key=True)
        self.key_status = QLabel()
        self._set_status_badge(cfg)
        layout.addWidget(self.key_status)

        key_row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("Вставьте API-ключ AIza... (пусто = не менять)")
        self.key_edit.setStyleSheet("background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:6px 9px;")
        clear_key_btn = QPushButton("Удалить ключ")
        clear_key_btn.setObjectName("DangerBtn")
        clear_key_btn.clicked.connect(self._clear_key)
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(clear_key_btn)
        layout.addLayout(key_row)

        grid = QGridLayout()
        grid.addWidget(QLabel("Модель:"), 0, 0)
        self.model_combo = QComboBox()
        for m in GEMINI_MODELS:
            self.model_combo.addItem(m["name"], m["id"])
        idx = self.model_combo.findData(cfg["model"])
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        grid.addWidget(self.model_combo, 0, 1)

        grid.addWidget(QLabel("Температура (0.0–1.5):"), 1, 0)
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.5)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setDecimals(1)
        self.temp_spin.setValue(float(cfg["temperature"]))
        grid.addWidget(self.temp_spin, 1, 1)
        layout.addLayout(grid)

        layout.addWidget(QLabel("Описание СТО / стиль ответов:"))
        self.note_edit = QTextEdit()
        self.note_edit.setMaximumHeight(78)
        self.note_edit.setPlainText(cfg["system_note"])
        layout.addWidget(self.note_edit)

        self.test_lbl = QLabel("")
        self.test_lbl.setWordWrap(True)
        self.test_lbl.setStyleSheet("font-size:11px;color:#334155;")
        layout.addWidget(self.test_lbl)

        btns = QHBoxLayout()
        test_btn = QPushButton("Проверить связь")
        test_btn.setObjectName("SecondaryBtn")
        test_btn.clicked.connect(self._test_conn)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save)
        btns.addWidget(test_btn)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

    def _set_status_badge(self, cfg: dict):
        if cfg["has_api_key"]:
            src = "ENV" if cfg["key_source"] == "env" else "SQLite"
            self.key_status.setText(f"Статус: подключён ({cfg['api_key_masked']}, {src})")
            self.key_status.setStyleSheet("color:#065f46;font-size:11px;font-weight:600;")
        else:
            self.key_status.setText("Статус: API-ключ не указан")
            self.key_status.setStyleSheet("color:#b45309;font-size:11px;font-weight:600;")

    def _clear_key(self):
        cfg = update_ai_config({"clear_key": True})
        self.key_edit.clear()
        self._set_status_badge(cfg)
        self.test_lbl.setText("Сохранённый API-ключ удалён из базы.")

    def _test_conn(self):
        key_val = self.key_edit.text().strip() or None
        model_val = self.model_combo.currentData()
        res = test_gemini_connection(key_val, model_val)
        if res.get("ok"):
            self.test_lbl.setText(f"✓ Успешно! Модель: {res['model']} · ответ: «{res['reply']}» · {res['latency_ms']} мс")
            self.test_lbl.setStyleSheet("color:#065f46;font-size:11px;font-weight:600;")
        else:
            self.test_lbl.setText(f"✕ {res.get('error', 'Ошибка')}")
            self.test_lbl.setStyleSheet("color:#b91c1c;font-size:11px;font-weight:600;")

    def _save(self):
        updates = {
            "model": self.model_combo.currentData(),
            "temperature": self.temp_spin.value(),
            "system_note": self.note_edit.toPlainText().strip(),
        }
        key_val = self.key_edit.text().strip()
        if key_val:
            updates["api_key"] = key_val
        update_ai_config(updates)
        self.accept()


class HistoryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AutoService Manager — История экспертных оценок (SQLite)")
        self.resize(860, 480)
        self.setStyleSheet(FIGMA_QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("Архив расчётов экспертной системы (SQLite)")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["№ расчёта", "Дата и время", "Рекомендованный вариант", "Сработавшие правила"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.table)

        close_btn = QPushButton("Закрыть")
        close_btn.setObjectName("SecondaryBtn")
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self.load_data()

    def load_data(self):
        history = get_history()
        self.table.setRowCount(len(history))
        for row, item in enumerate(history):
            self.table.setRowHeight(row, 34)
            id_item = QTableWidgetItem(f"#{item['id']}")
            id_item.setFont(QFont("Consolas", 10))
            self.table.setItem(row, 0, id_item)
            self.table.setItem(row, 1, QTableWidgetItem(item["created_at"]))
            best_item = QTableWidgetItem(item["best_alternative"])
            best_item.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row, 2, best_item)
            rules_str = " · ".join([r["rule"].split(":")[0] for r in item["triggered_rules"]])
            self.table.setItem(row, 3, QTableWidgetItem(rules_str))


class ExpertSystemWindow(QMainWindow):
    PAGE_TITLES = [
        "Экспертная оценка",
        "Веса и пресеты",
        "Заказ-наряды (SQLite)",
        "Архив SQLite",
        "ИИ-Поддержка",
    ]

    def __init__(self):
        super().__init__()
        init_db()
        self.setWindowTitle("AutoService Manager — Экспертная оценка и СППР")
        self.resize(1380, 880)
        self.setStyleSheet(FIGMA_QSS)

        self.spinboxes = {}
        self.weight_spins = {}
        self.ahp_combos = {}
        self.last_ahp_result = None
        self.rule_spins = {}
        self.nav_buttons = []
        self.current_weights = {c["id"]: int(round(c["weight"] * 100)) for c in CRITERIA}
        self.last_eval_result = None
        self._support_worker = None
        self._last_fingerprint = get_db_fingerprint()

        root_widget = QWidget()
        root_widget.setObjectName("MainBg")
        self.setCentralWidget(root_widget)
        root_layout = QHBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ================= 1. LEFT SIDEBAR =================
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 16, 14, 14)
        sb_layout.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel("AS")
        logo.setObjectName("LogoBadge")
        logo.setFixedSize(32, 32)
        logo.setAlignment(Qt.AlignCenter)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        b_title = QLabel("AutoService")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel("Manager · Desktop СППР")
        b_sub.setObjectName("BrandSub")
        brand_text.addWidget(b_title)
        brand_text.addWidget(b_sub)

        brand_row.addWidget(logo)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(10)

        nav_lbl = QLabel("РАБОЧЕЕ ПРОСТРАНСТВО")
        nav_lbl.setObjectName("NavSection")
        sb_layout.addWidget(nav_lbl)

        for idx, text in enumerate(self.PAGE_TITLES):
            btn = QPushButton(f"  {text}")
            btn.setProperty("class", "NavBtnActive" if idx == 0 else "NavBtn")
            btn.clicked.connect(lambda _, i=idx: self.switch_page(i))
            self.nav_buttons.append(btn)
            sb_layout.addWidget(btn)

        sb_layout.addSpacing(12)

        shift_card = QFrame()
        shift_card.setObjectName("ShiftCard")
        sc_layout = QVBoxLayout(shift_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(2)
        sc_t = QLabel("Смена открыта · WAL")
        sc_t.setStyleSheet("color: #e2e8f0; font-size: 11px; font-weight: 600;")
        sc_s = QLabel("09:00–19:00 · Алматы")
        sc_s.setStyleSheet("color: #94a3b8; font-size: 11px;")
        sc_layout.addWidget(sc_t)
        sc_layout.addWidget(sc_s)
        sb_layout.addWidget(shift_card)

        sb_layout.addStretch()

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("background-color: rgba(255,255,255,0.08); max-height: 1px;")
        sb_layout.addWidget(line)

        user_row = QHBoxLayout()
        user_row.setSpacing(10)
        avatar = QLabel("АК")
        avatar.setObjectName("UserAvatar")
        avatar.setFixedSize(32, 32)
        avatar.setAlignment(Qt.AlignCenter)

        u_info = QVBoxLayout()
        u_info.setSpacing(0)
        u_name = QLabel("Алексей Ким")
        u_name.setStyleSheet("color: #f1f5f9; font-size: 12px; font-weight: 600;")
        u_role = QLabel("Мастер-приёмщик")
        u_role.setStyleSheet("color: #64748b; font-size: 11px;")
        u_info.addWidget(u_name)
        u_info.addWidget(u_role)

        user_row.addWidget(avatar)
        user_row.addLayout(u_info)
        user_row.addStretch()
        sb_layout.addLayout(user_row)

        root_layout.addWidget(sidebar)

        # ================= 2. RIGHT WORKSPACE =================
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(44)
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(24, 0, 24, 0)

        bc1 = QLabel("Автосервис  /")
        bc1.setObjectName("TopBreadcrumbMuted")
        self.bc_active = QLabel(self.PAGE_TITLES[0])
        self.bc_active.setObjectName("TopBreadcrumbActive")
        tb_layout.addWidget(bc1)
        tb_layout.addSpacing(8)
        tb_layout.addWidget(self.bc_active)
        tb_layout.addStretch()

        self.sync_lbl = QLabel("● Синхр.: активна")
        self.sync_lbl.setStyleSheet("color: #86efac; font-size: 11px; font-weight: 600;")
        self.sync_btn = QPushButton("Автосинхр.: ВКЛ")
        self.sync_btn.setStyleSheet(
            "background-color: #232934; color: #e2e8f0; border: 1px solid #334155; "
            "border-radius: 5px; padding: 3px 9px; font-size: 11px;"
        )
        self.sync_btn.clicked.connect(self.toggle_auto_sync)

        tb_layout.addWidget(self.sync_lbl)
        tb_layout.addSpacing(8)
        tb_layout.addWidget(self.sync_btn)
        tb_layout.addSpacing(12)

        days_ru = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
        months_ru = [
            "января", "февраля", "марта", "апреля", "мая", "июня",
            "июля", "августа", "сентября", "октября", "ноября", "декабря",
        ]
        now = datetime.now()
        date_str = f"{days_ru[now.weekday()]}, {now.day} {months_ru[now.month - 1]} {now.year}  |  SQLite"
        date_lbl = QLabel(date_str)
        date_lbl.setObjectName("TopDate")
        tb_layout.addWidget(date_lbl)
        right_col.addWidget(topbar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_eval_page())
        self.stack.addWidget(self._build_weights_page())
        self.stack.addWidget(self._build_orders_page())
        self.stack.addWidget(self._build_history_page())
        self.stack.addWidget(self._build_support_page())

        right_col.addWidget(self.stack)
        root_layout.addLayout(right_col)

        self.refresh_orders_data()
        self.refresh_history_page()
        self.refresh_support_page()
        self._load_rules_into_ui()
        self._recalc_ahp()
        self.calculate(save=False)

        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(5000)
        self.sync_timer.timeout.connect(self._poll_db_sync)
        self.sync_timer.start()

    # ---------------- Page Builders ----------------

    def _make_scroll_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #f4f5f7;")
        content = QWidget()
        content.setObjectName("MainBg")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        scroll.setWidget(content)
        return scroll, layout

    def _build_eval_page(self) -> QWidget:
        scroll, c_layout = self._make_scroll_page()

        title_row = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        p_title = QLabel("Экспертная оценка и выбор стратегии ремонта")
        p_title.setObjectName("PageTitle")
        p_sub = QLabel("Взвешенная балльная оценка · 3 эксперта · настраиваемые веса · индекс согласованности · 8 правил ЕСЛИ–ТО")
        p_sub.setObjectName("PageSub")
        t_col.addWidget(p_title)
        t_col.addWidget(p_sub)

        self.pdf_btn = QPushButton("Экспорт PDF")
        self.pdf_btn.setObjectName("SecondaryBtn")
        self.pdf_btn.clicked.connect(self.export_pdf)

        self.apply_order_btn = QPushButton("Применить к заказу")
        self.apply_order_btn.setObjectName("SecondaryBtn")
        self.apply_order_btn.setEnabled(False)
        self.apply_order_btn.clicked.connect(self.apply_current_eval_to_order)

        self.hist_btn = QPushButton("История (окно)")
        self.hist_btn.setObjectName("SecondaryBtn")
        self.hist_btn.clicked.connect(self.show_history)

        self.calc_btn = QPushButton("Рассчитать")
        self.calc_btn.setObjectName("PrimaryBtn")
        self.calc_btn.clicked.connect(lambda: self.calculate(save=True))

        title_row.addLayout(t_col)
        title_row.addStretch()
        title_row.addWidget(self.pdf_btn)
        title_row.addWidget(self.apply_order_btn)
        title_row.addWidget(self.hist_btn)
        title_row.addWidget(self.calc_btn)
        c_layout.addLayout(title_row)

        # Summary Strip
        strip = QFrame()
        strip.setObjectName("SummaryStrip")
        st_layout = QHBoxLayout(strip)
        st_layout.setContentsMargins(16, 9, 16, 9)
        self.strip_lbl = QLabel()
        self.strip_lbl.setProperty("class", "StripText")
        self._update_summary_strip()
        st_layout.addWidget(self.strip_lbl)
        st_layout.addStretch()
        c_layout.addWidget(strip)

        # Context Parameters Card
        ctx_card = QFrame()
        ctx_card.setProperty("class", "Card")
        ctx_v = QVBoxLayout(ctx_card)
        ctx_v.setContentsMargins(16, 12, 16, 14)
        ctx_v.setSpacing(10)

        ctx_head = QHBoxLayout()
        ctx_title = QLabel("Параметры заказ-наряда (входные факты для правил «ЕСЛИ–ТО»)")
        ctx_title.setProperty("class", "CardTitle")
        ctx_head.addWidget(ctx_title)
        ctx_head.addStretch()
        ctx_v.addLayout(ctx_head)

        ctx_grid = QHBoxLayout()
        ctx_grid.setSpacing(12)

        def make_field(label_text, widget):
            box = QVBoxLayout()
            box.setSpacing(4)
            lbl = QLabel(label_text)
            lbl.setProperty("class", "FieldLabel")
            box.addWidget(lbl)
            box.addWidget(widget)
            return box

        self.order_combo = QComboBox()
        self.order_combo.currentIndexChanged.connect(self._on_order_combo_changed)

        self.mileage_input = QSpinBox()
        self.mileage_input.setRange(0, 1000000)
        self.mileage_input.setValue(186420)
        self.mileage_input.setSuffix(" км")

        self.work_cost_input = QSpinBox()
        self.work_cost_input.setRange(0, 2000000)
        self.work_cost_input.setSingleStep(5000)
        self.work_cost_input.setValue(35000)
        self.work_cost_input.setSuffix(" ₸")

        self.urgency_combo = QComboBox()
        self.urgency_combo.addItem("Обычная (2–3 дня)", "normal")
        self.urgency_combo.addItem("Высокая (Срочно сегодня)", "high")

        self.budget_combo = QComboBox()
        self.budget_combo.addItem("B · Проверенные аналоги", "B")
        self.budget_combo.addItem("A · Оригинальные детали", "A")
        self.budget_combo.addItem("C · Базовый ремонт", "C")

        ctx_grid.addLayout(make_field("Заказ-наряд из SQLite", self.order_combo), 2)
        ctx_grid.addLayout(make_field("Пробег автомобиля", self.mileage_input), 1)
        ctx_grid.addLayout(make_field("Стоимость работ", self.work_cost_input), 1)
        ctx_grid.addLayout(make_field("Срочность", self.urgency_combo), 1)
        ctx_grid.addLayout(make_field("Запрос клиента", self.budget_combo), 1)
        ctx_v.addLayout(ctx_grid)
        c_layout.addWidget(ctx_card)

        # Middle Grid: Criteria Table + Expert Scores
        mid_row = QHBoxLayout()
        mid_row.setSpacing(14)

        crit_card = QFrame()
        crit_card.setProperty("class", "Card")
        crit_v = QVBoxLayout(crit_card)
        crit_v.setContentsMargins(16, 14, 16, 14)
        crit_v.setSpacing(10)

        c_head = QHBoxLayout()
        ct1 = QLabel("Критерии и текущие веса")
        ct1.setProperty("class", "CardTitle")
        edit_w_btn = QPushButton("Настроить веса →")
        edit_w_btn.setObjectName("SecondaryBtn")
        edit_w_btn.clicked.connect(lambda: self.switch_page(1))
        c_head.addWidget(ct1)
        c_head.addStretch()
        c_head.addWidget(edit_w_btn)
        crit_v.addLayout(c_head)

        self.crit_table = QTableWidget(len(CRITERIA), 3)
        self.crit_table.setHorizontalHeaderLabels(["Критерий", "Вес", "Описание"])
        self.crit_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.crit_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.crit_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.crit_table.verticalHeader().setVisible(False)
        self.crit_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.crit_table.setMinimumHeight(195)
        self._populate_crit_table()
        crit_v.addWidget(self.crit_table)
        mid_row.addWidget(crit_card, 5)

        scores_card = QFrame()
        scores_card.setProperty("class", "Card")
        sc_v = QVBoxLayout(scores_card)
        sc_v.setContentsMargins(16, 14, 16, 14)
        sc_v.setSpacing(10)

        s_head = QHBoxLayout()
        st1 = QLabel("Форма оценок экспертной комиссии")
        st1.setProperty("class", "CardTitle")
        self.conflict_badge = QLabel("Расхождений нет")
        self.conflict_badge.setStyleSheet(
            "background-color: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; "
            "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
        )
        s_head.addWidget(st1)
        s_head.addStretch()
        s_head.addWidget(self.conflict_badge)
        sc_v.addLayout(s_head)

        self.alt_tabs = QTabWidget()
        for alt in ALTERNATIVES:
            tab = QWidget()
            tab.setStyleSheet("background: #ffffff;")
            t_layout = QVBoxLayout(tab)
            t_layout.setContentsMargins(8, 8, 8, 8)
            table = QTableWidget(len(CRITERIA), 4)
            table.setHorizontalHeaderLabels([
                "Критерий",
                "Волков (Механик)",
                "Алиев (Диагност)",
                "Ким (Приёмщик)",
            ])
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
            table.verticalHeader().setVisible(False)
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            table.setMinimumHeight(165)
            for row, crit in enumerate(CRITERIA):
                table.setRowHeight(row, 34)
                table.setItem(row, 0, QTableWidgetItem(crit["name"]))
                for exp_idx in range(3):
                    sb = QSpinBox()
                    sb.setRange(1, 10)
                    sb.setValue(DEFAULT_SCORES[alt["id"]][crit["id"]][exp_idx])
                    sb.setAlignment(Qt.AlignCenter)
                    sb.valueChanged.connect(self._update_conflict_highlights)
                    table.setCellWidget(row, exp_idx + 1, sb)
                    self.spinboxes[(alt["id"], crit["id"], exp_idx)] = sb
            t_layout.addWidget(table)
            self.alt_tabs.addTab(tab, alt["name"].split(" (")[0])

        sc_v.addWidget(self.alt_tabs)
        mid_row.addWidget(scores_card, 6)
        c_layout.addLayout(mid_row)

        # Bottom Grid: Results Table + Recommendations
        bot_row = QHBoxLayout()
        bot_row.setSpacing(14)

        res_card = QFrame()
        res_card.setProperty("class", "Card")
        res_v = QVBoxLayout(res_card)
        res_v.setContentsMargins(16, 14, 16, 14)
        res_v.setSpacing(10)

        rt1 = QLabel("Рейтинг альтернатив и визуальная шкала")
        rt1.setProperty("class", "CardTitle")
        res_v.addWidget(rt1)

        self.res_table = QTableWidget(len(ALTERNATIVES), 5)
        self.res_table.setHorizontalHeaderLabels(["Ранг", "Альтернатива", "Балл", "Шкала", "Статус"])
        self.res_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.res_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.res_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.res_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.res_table.setColumnWidth(3, 120)
        self.res_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.res_table.verticalHeader().setVisible(False)
        self.res_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.res_table.setMinimumHeight(165)
        res_v.addWidget(self.res_table)
        bot_row.addWidget(res_card, 5)

        rec_card = QFrame()
        rec_card.setProperty("class", "Card")
        rec_v = QVBoxLayout(rec_card)
        rec_v.setContentsMargins(16, 14, 16, 14)
        rec_v.setSpacing(10)

        rec_head = QHBoxLayout()
        rect1 = QLabel("Рекомендации и объяснение результата")
        rect1.setProperty("class", "CardTitle")
        self.db_badge = QLabel("Предпросмотр")
        rec_head.addWidget(rect1)
        rec_head.addStretch()
        rec_head.addWidget(self.db_badge)
        rec_v.addLayout(rec_head)

        self.rec_output = QTextEdit()
        self.rec_output.setObjectName("RecOutput")
        self.rec_output.setReadOnly(True)
        self.rec_output.setMinimumHeight(210)
        rec_v.addWidget(self.rec_output)
        bot_row.addWidget(rec_card, 6)

        c_layout.addLayout(bot_row)
        self._update_conflict_highlights()
        return scroll

    def _build_weights_page(self) -> QWidget:
        scroll, layout = self._make_scroll_page()

        title = QLabel("Настройка весов критериев и пресеты")
        title.setObjectName("PageTitle")
        sub = QLabel("Задайте приоритеты критериев (сумма должна составлять 100%) или выберите готовый сценарий ремонта")
        sub.setObjectName("PageSub")
        layout.addWidget(title)
        layout.addWidget(sub)

        presets_card = QFrame()
        presets_card.setProperty("class", "Card")
        pv = QVBoxLayout(presets_card)
        pv.setContentsMargins(16, 14, 16, 14)
        pv.setSpacing(10)
        pt = QLabel("Готовые пресеты сценариев")
        pt.setProperty("class", "CardTitle")
        pv.addWidget(pt)
        prow = QHBoxLayout()
        for pid, pinfo in WEIGHT_PRESETS.items():
            btn = QPushButton(pinfo["name"])
            btn.setObjectName("SecondaryBtn")
            btn.setToolTip(pinfo["desc"])
            btn.clicked.connect(lambda _, key=pid: self.apply_weight_preset(key))
            prow.addWidget(btn)
        prow.addStretch()
        pv.addLayout(prow)
        layout.addWidget(presets_card)

        weights_card = QFrame()
        weights_card.setProperty("class", "Card")
        wv = QVBoxLayout(weights_card)
        wv.setContentsMargins(16, 14, 16, 14)
        wv.setSpacing(10)

        w_head = QHBoxLayout()
        wt = QLabel("Индивидуальная настройка весов (%)")
        wt.setProperty("class", "CardTitle")
        self.weights_sum_lbl = QLabel("Сумма: 100%")
        w_head.addWidget(wt)
        w_head.addStretch()
        w_head.addWidget(self.weights_sum_lbl)
        wv.addLayout(w_head)

        for c in CRITERIA:
            row = QHBoxLayout()
            lbl = QLabel(f"<b>{c['name']}</b><br><span style='color:#64748b;font-size:11px;'>{c['desc']}</span>")
            sb = QSpinBox()
            sb.setRange(0, 100)
            sb.setSuffix(" %")
            sb.setValue(self.current_weights[c["id"]])
            sb.setFixedWidth(100)
            sb.valueChanged.connect(self._on_weight_spin_changed)
            self.weight_spins[c["id"]] = sb
            row.addWidget(lbl, 1)
            row.addWidget(sb)
            wv.addLayout(row)

        btn_row = QHBoxLayout()
        apply_btn = QPushButton("Применить и перейти к расчёту")
        apply_btn.setObjectName("PrimaryBtn")
        apply_btn.clicked.connect(self._apply_weights_and_return)
        btn_row.addStretch()
        btn_row.addWidget(apply_btn)
        wv.addLayout(btn_row)
        layout.addWidget(weights_card)

        # ---- AHP (Saaty) Card ----
        ahp_card = QFrame()
        ahp_card.setProperty("class", "Card")
        av = QVBoxLayout(ahp_card)
        av.setContentsMargins(16, 14, 16, 14)
        av.setSpacing(10)

        a_head = QHBoxLayout()
        at = QLabel("Метод анализа иерархий (МАИ / Саати)")
        at.setProperty("class", "CardTitle")
        self.ahp_cr_lbl = QLabel("CR: 0.0% · Согласовано")
        a_head.addWidget(at)
        a_head.addStretch()
        a_head.addWidget(self.ahp_cr_lbl)
        av.addLayout(a_head)

        short_names = {"cost": "Стоимость", "reliability": "Надёжность", "speed": "Скорость", "compatibility": "Безопасность"}
        saaty_items = [
            ("1/9", 1 / 9), ("1/7", 1 / 7), ("1/5", 1 / 5), ("1/3", 1 / 3), ("1/2", 1 / 2),
            ("1 (равны)", 1.0), ("2", 2.0), ("3", 3.0), ("5", 5.0), ("7", 7.0), ("9", 9.0),
        ]
        default_pairs = {
            "cost_reliability": 1.0,
            "cost_speed": 2.0,
            "cost_compatibility": 2.0,
            "reliability_speed": 2.0,
            "reliability_compatibility": 2.0,
            "speed_compatibility": 1.0,
        }
        ahp_grid = QGridLayout()
        ahp_grid.setSpacing(8)
        row_idx = 0
        for i in range(len(CRIT_ORDER)):
            for j in range(i + 1, len(CRIT_ORDER)):
                c1, c2 = CRIT_ORDER[i], CRIT_ORDER[j]
                key = f"{c1}_{c2}"
                lbl = QLabel(f"{short_names[c1]}  vs  {short_names[c2]}")
                lbl.setProperty("class", "FieldLabel")
                cb = QComboBox()
                for text, val in saaty_items:
                    cb.addItem(text, val)
                target = default_pairs.get(key, 1.0)
                for k_idx in range(cb.count()):
                    if abs(cb.itemData(k_idx) - target) < 0.02:
                        cb.setCurrentIndex(k_idx)
                        break
                cb.currentIndexChanged.connect(self._recalc_ahp)
                self.ahp_combos[key] = cb
                ahp_grid.addWidget(lbl, row_idx // 2, (row_idx % 2) * 2)
                ahp_grid.addWidget(cb, row_idx // 2, (row_idx % 2) * 2 + 1)
                row_idx += 1
        av.addLayout(ahp_grid)

        self.ahp_summary_lbl = QLabel("")
        self.ahp_summary_lbl.setStyleSheet("color: #334155; font-size: 12px;")
        av.addWidget(self.ahp_summary_lbl)

        a_btns = QHBoxLayout()
        ahp_apply_btn = QPushButton("Применить веса МАИ")
        ahp_apply_btn.setObjectName("PrimaryBtn")
        ahp_apply_btn.clicked.connect(self.apply_ahp_weights)
        a_btns.addStretch()
        a_btns.addWidget(ahp_apply_btn)
        av.addLayout(a_btns)
        layout.addWidget(ahp_card)

        # ---- Rules Thresholds Card ----
        rules_card = QFrame()
        rules_card.setProperty("class", "Card")
        rv = QVBoxLayout(rules_card)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(10)
        rt = QLabel("Пороги продукционных правил «ЕСЛИ–ТО» (SQLite)")
        rt.setProperty("class", "CardTitle")
        rv.addWidget(rt)

        r_grid = QGridLayout()
        r_grid.setSpacing(8)

        r1_sb = QSpinBox(); r1_sb.setRange(0, 1000000); r1_sb.setSingleStep(5000); r1_sb.setSuffix(" км")
        r3_sb = QSpinBox(); r3_sb.setRange(0, 5000000); r3_sb.setSingleStep(1000); r3_sb.setSuffix(" ₸")
        r4_sb = QDoubleSpinBox(); r4_sb.setRange(0.0, 9.0); r4_sb.setSingleStep(0.1); r4_sb.setDecimals(1)
        r6_sb = QDoubleSpinBox(); r6_sb.setRange(1.0, 10.0); r6_sb.setSingleStep(0.1); r6_sb.setDecimals(1)
        r8_sb = QDoubleSpinBox(); r8_sb.setRange(0.0, 100.0); r8_sb.setSingleStep(1.0); r8_sb.setDecimals(1); r8_sb.setSuffix(" %")

        self.rule_spins = {
            "rule1_mileage": r1_sb,
            "rule3_work_cost": r3_sb,
            "rule4_score_diff": r4_sb,
            "rule6_high_score": r6_sb,
            "rule8_min_consensus": r8_sb,
        }
        rule_labels = [
            ("Правило 1: Пробег >", r1_sb),
            ("Правило 3: Работы ≥", r3_sb),
            ("Правило 4: Разница B−C >", r4_sb),
            ("Правило 6: Высокий балл ≥", r6_sb),
            ("Правило 8: Мин. согласованность", r8_sb),
        ]
        for idx, (text, widget) in enumerate(rule_labels):
            lbl = QLabel(text)
            lbl.setProperty("class", "FieldLabel")
            r_grid.addWidget(lbl, idx // 2, (idx % 2) * 2)
            r_grid.addWidget(widget, idx // 2, (idx % 2) * 2 + 1)
        rv.addLayout(r_grid)

        r_btns = QHBoxLayout()
        save_rules_btn = QPushButton("Сохранить пороги правил")
        save_rules_btn.setObjectName("SecondaryBtn")
        save_rules_btn.clicked.connect(self._save_rules_from_ui)
        r_btns.addStretch()
        r_btns.addWidget(save_rules_btn)
        rv.addLayout(r_btns)
        layout.addWidget(rules_card)

        layout.addStretch()

        self._update_weights_sum_label()
        return scroll

    def _build_orders_page(self) -> QWidget:
        scroll, layout = self._make_scroll_page()

        head = QHBoxLayout()
        t_col = QVBoxLayout()
        title = QLabel("Заказ-наряды из базы SQLite")
        title.setObjectName("PageTitle")
        sub = QLabel("Выберите заказ-наряд, чтобы автоматически подставить его пробег, стоимость работ и бюджет в СППР")
        sub.setObjectName("PageSub")
        t_col.addWidget(title)
        t_col.addWidget(sub)

        ref_btn = QPushButton("Обновить")
        ref_btn.setObjectName("SecondaryBtn")
        ref_btn.clicked.connect(self.refresh_orders_data)

        load_btn = QPushButton("Загрузить выбранный в СППР")
        load_btn.setObjectName("PrimaryBtn")
        load_btn.clicked.connect(self._load_selected_order_from_table)

        head.addLayout(t_col)
        head.addStretch()
        head.addWidget(ref_btn)
        head.addWidget(load_btn)
        layout.addLayout(head)

        card = QFrame()
        card.setProperty("class", "Card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 14, 14, 14)

        self.orders_table = QTableWidget()
        self.orders_table.setColumnCount(7)
        self.orders_table.setHorizontalHeaderLabels([
            "№", "Клиент", "Автомобиль", "Пробег", "Работы, ₸", "Стратегия", "Статус"
        ])
        self.orders_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.orders_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.orders_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.orders_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.orders_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.orders_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.orders_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.orders_table.verticalHeader().setVisible(False)
        self.orders_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.orders_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        cv.addWidget(self.orders_table)
        layout.addWidget(card, 1)
        return scroll

    def _build_history_page(self) -> QWidget:
        scroll, layout = self._make_scroll_page()

        head = QHBoxLayout()
        t_col = QVBoxLayout()
        title = QLabel("Архив экспертных оценок (SQLite)")
        title.setObjectName("PageTitle")
        sub = QLabel("Просмотр, загрузка прошлых матриц оценок обратно в форму и удаление записей")
        sub.setObjectName("PageSub")
        t_col.addWidget(title)
        t_col.addWidget(sub)

        ref_btn = QPushButton("Обновить")
        ref_btn.setObjectName("SecondaryBtn")
        ref_btn.clicked.connect(self.refresh_history_page)

        restore_btn = QPushButton("Загрузить в форму")
        restore_btn.setObjectName("PrimaryBtn")
        restore_btn.clicked.connect(self._restore_selected_history)

        del_btn = QPushButton("Удалить запись")
        del_btn.setObjectName("DangerBtn")
        del_btn.clicked.connect(self._delete_selected_history)

        head.addLayout(t_col)
        head.addStretch()
        head.addWidget(ref_btn)
        head.addWidget(restore_btn)
        head.addWidget(del_btn)
        layout.addLayout(head)

        card = QFrame()
        card.setProperty("class", "Card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 14, 14, 14)

        self.history_table = QTableWidget()
        self.history_table.setColumnCount(5)
        self.history_table.setHorizontalHeaderLabels([
            "№", "Дата и время", "Контекст", "Рекомендовано", "Сработавшие правила"
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.history_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.history_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.history_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.history_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        cv.addWidget(self.history_table)
        layout.addWidget(card, 1)
        return scroll

    def _build_support_page(self) -> QWidget:
        scroll, layout = self._make_scroll_page()

        head = QHBoxLayout()
        t_col = QVBoxLayout()
        title = QLabel("ИИ-помощник службы поддержки СТО")
        title.setObjectName("PageTitle")
        sub = QLabel("Google Gemini API с памятью диалога и живым доступом к базе SQLite (синхронизация с Web)")
        sub.setObjectName("PageSub")
        t_col.addWidget(title)
        t_col.addWidget(sub)

        self.ai_status_badge = QLabel()
        self._update_ai_status_badge()

        clear_btn = QPushButton("Очистить чат")
        clear_btn.setObjectName("DangerBtn")
        clear_btn.clicked.connect(self._clear_support_chat)

        head.addLayout(t_col)
        head.addStretch()
        head.addWidget(self.ai_status_badge)
        head.addWidget(clear_btn)
        layout.addLayout(head)

        chips_row = QHBoxLayout()
        for label, prompt in (
            ("Стук при повороте", "Стук справа при повороте — что проверить и сколько примерно выйдет?"),
            ("Сравни A/B/C #1001", "Сравни варианты A, B и C для заказа #1001"),
            ("Письмо #1003", "Составь вежливое сообщение клиенту #1003 о статусе запчастей"),
            ("Отчёт по смене", "Сделай краткий отчёт по текущей смене и нагрузке мастеров"),
        ):
            b = QPushButton(label)
            b.setObjectName("SecondaryBtn")
            b.clicked.connect(lambda _, msg=prompt: self._send_support_message(msg))
            chips_row.addWidget(b)
        chips_row.addStretch()
        layout.addLayout(chips_row)

        chat_card = QFrame()
        chat_card.setProperty("class", "Card")
        cv = QVBoxLayout(chat_card)
        cv.setContentsMargins(14, 14, 14, 14)
        cv.setSpacing(10)

        self.support_output = QTextEdit()
        self.support_output.setObjectName("RecOutput")
        self.support_output.setReadOnly(True)
        self.support_output.setMinimumHeight(420)
        cv.addWidget(self.support_output, 1)

        inp_row = QHBoxLayout()
        self.support_input = QLineEdit()
        self.support_input.setPlaceholderText("Задайте любой вопрос по ситуации на СТО...")
        self.support_input.setStyleSheet(
            "background:#ffffff;border:1px solid #cbd5e1;border-radius:6px;padding:7px 10px;font-size:12px;"
        )
        self.support_input.returnPressed.connect(lambda: self._send_support_message())

        self.support_send_btn = QPushButton("Отправить")
        self.support_send_btn.setObjectName("PrimaryBtn")
        self.support_send_btn.clicked.connect(lambda: self._send_support_message())

        inp_row.addWidget(self.support_input, 1)
        inp_row.addWidget(self.support_send_btn)
        cv.addLayout(inp_row)

        layout.addWidget(chat_card, 1)
        return scroll

    # ---------------- Navigation & Helpers ----------------

    def switch_page(self, index: int):
        self.stack.setCurrentIndex(index)
        self.bc_active.setText(self.PAGE_TITLES[index])
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("class", "NavBtnActive" if i == index else "NavBtn")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 2:
            self.refresh_orders_data()
        elif index == 3:
            self.refresh_history_page()
        elif index == 4:
            self.refresh_support_page()

    def _populate_crit_table(self):
        for i, c in enumerate(CRITERIA):
            self.crit_table.setRowHeight(i, 38)
            name_it = QTableWidgetItem(c["name"])
            name_it.setFont(QFont("Segoe UI", 10, QFont.Bold))
            w_pct = self.current_weights[c["id"]]
            w_it = QTableWidgetItem(f"{w_pct}%")
            w_it.setTextAlignment(Qt.AlignCenter)
            w_it.setFont(QFont("Consolas", 10, QFont.Bold))
            self.crit_table.setItem(i, 0, name_it)
            self.crit_table.setItem(i, 1, w_it)
            self.crit_table.setItem(i, 2, QTableWidgetItem(c["desc"]))

    def _update_summary_strip(self):
        w_str = "/".join(f"{self.current_weights[c['id']]}%" for c in CRITERIA)
        self.strip_lbl.setText(
            f"Метод: Взвешенная оценка (1–10)   |   "
            f"Веса: {w_str}   |   "
            f"Альтернативы: 3 (A, B, C)   |   "
            f"Эксперты: 3   |   "
            f"Правил: 8   |   "
            f"БД: SQLite WAL"
        )

    def _update_weights_sum_label(self):
        total = sum(sb.value() for sb in self.weight_spins.values())
        self.weights_sum_lbl.setText(f"Сумма: {total}%")
        if total == 100:
            self.weights_sum_lbl.setStyleSheet(
                "background:#ecfdf5;color:#065f46;border:1px solid #a7f3d0;border-radius:4px;padding:3px 9px;font-weight:600;"
            )
        else:
            self.weights_sum_lbl.setStyleSheet(
                "background:#fef2f2;color:#b91c1c;border:1px solid #fecaca;border-radius:4px;padding:3px 9px;font-weight:600;"
            )

    def _on_weight_spin_changed(self):
        self._update_weights_sum_label()

    def apply_weight_preset(self, preset_key: str):
        preset = WEIGHT_PRESETS.get(preset_key)
        if not preset:
            return
        for cid, w in preset["weights"].items():
            pct = int(round(w * 100))
            self.weight_spins[cid].setValue(pct)
            self.current_weights[cid] = pct
        self._update_weights_sum_label()
        self._populate_crit_table()
        self._update_summary_strip()

    def _apply_weights_and_return(self):
        total = sum(sb.value() for sb in self.weight_spins.values())
        if total != 100:
            QMessageBox.warning(self, "Некорректная сумма весов", f"Сумма весов должна быть 100% (сейчас {total}%).")
            return
        for cid, sb in self.weight_spins.items():
            self.current_weights[cid] = sb.value()
        self._populate_crit_table()
        self._update_summary_strip()
        self.switch_page(0)
        self.calculate(save=False)

    def _update_conflict_highlights(self):
        conflicts = 0
        for alt in ALTERNATIVES:
            for crit in CRITERIA:
                sbs = [self.spinboxes[(alt["id"], crit["id"], i)] for i in range(3)]
                vals = [sb.value() for sb in sbs]
                is_conf = (max(vals) - min(vals)) >= 4
                if is_conf:
                    conflicts += 1
                style = "border: 1.5px solid #ef4444; background-color: #fef2f2; color: #991b1b; font-weight: 600;" if is_conf else ""
                for sb in sbs:
                    sb.setStyleSheet(style)
        if conflicts > 0:
            self.conflict_badge.setText(f"Спорных строк: {conflicts}")
            self.conflict_badge.setStyleSheet(
                "background-color: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; "
                "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.conflict_badge.setText("Расхождений нет")
            self.conflict_badge.setStyleSheet(
                "background-color: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; "
                "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )

    def refresh_orders_data(self):
        orders = list_orders()
        self.orders_table.setRowCount(len(orders))
        self.order_combo.blockSignals(True)
        prev_oid = self.order_combo.currentData()
        self.order_combo.clear()
        self.order_combo.addItem("— Ввести вручную —", None)
        for row, o in enumerate(orders):
            self.order_combo.addItem(f"#{o['id']} · {o['car']} ({o['mileage']:,} км)".replace(",", " "), o)
            self.orders_table.setRowHeight(row, 34)
            id_it = QTableWidgetItem(f"#{o['id']}")
            id_it.setData(Qt.UserRole, o)
            self.orders_table.setItem(row, 0, id_it)
            self.orders_table.setItem(row, 1, QTableWidgetItem(o["client"]))
            self.orders_table.setItem(row, 2, QTableWidgetItem(o["car"]))
            self.orders_table.setItem(row, 3, QTableWidgetItem(f"{o['mileage']:,} км".replace(",", " ")))
            self.orders_table.setItem(row, 4, QTableWidgetItem(f"{o['work_cost']:,}".replace(",", " ")))
            self.orders_table.setItem(row, 5, QTableWidgetItem(o["budget_level"]))
            self.orders_table.setItem(row, 6, QTableWidgetItem(o["status"]))
        if prev_oid and isinstance(prev_oid, dict):
            for idx in range(1, self.order_combo.count()):
                data = self.order_combo.itemData(idx)
                if data and data["id"] == prev_oid["id"]:
                    self.order_combo.setCurrentIndex(idx)
                    break
        self.order_combo.blockSignals(False)
        self._update_apply_btn_state()

    def _on_order_combo_changed(self):
        order = self.order_combo.currentData()
        if order:
            self.mileage_input.setValue(int(order["mileage"]))
            self.work_cost_input.setValue(int(order["work_cost"]))
            bl = str(order.get("budget_level", "")).strip()
            target_code = bl[:1] if bl[:1] in ("A", "B", "C") else "B"
            idx = self.budget_combo.findData(target_code)
            if idx >= 0:
                self.budget_combo.setCurrentIndex(idx)
        self._update_apply_btn_state()

    def _load_selected_order_from_table(self):
        row = self.orders_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Выбор заказа", "Выберите строку с заказ-нарядом в таблице.")
            return
        order = self.orders_table.item(row, 0).data(Qt.UserRole)
        if not order:
            return
        for idx in range(1, self.order_combo.count()):
            data = self.order_combo.itemData(idx)
            if data and data["id"] == order["id"]:
                self.order_combo.setCurrentIndex(idx)
                break
        self.switch_page(0)

    def _update_apply_btn_state(self):
        has_order = self.order_combo.currentData() is not None
        has_saved_eval = bool(self.last_eval_result and self.last_eval_result.get("eval_id"))
        self.apply_order_btn.setEnabled(has_order and has_saved_eval)

    def refresh_history_page(self):
        history = get_history()
        self.history_table.setRowCount(len(history))
        for row, item in enumerate(history):
            self.history_table.setRowHeight(row, 34)
            id_it = QTableWidgetItem(f"#{item['id']}")
            id_it.setData(Qt.UserRole, item["id"])
            id_it.setFont(QFont("Consolas", 10))
            ctx = item.get("order_context") or {}
            ctx_parts = []
            if ctx.get("order_label"):
                ctx_parts.append(str(ctx["order_label"]))
            if "mileage" in ctx:
                ctx_parts.append(f"{ctx['mileage']} км")
            if "work_cost" in ctx:
                ctx_parts.append(f"{ctx['work_cost']} ₸")
            rules_str = " · ".join([r["rule"].split(":")[0] for r in item["triggered_rules"]])
            self.history_table.setItem(row, 0, id_it)
            self.history_table.setItem(row, 1, QTableWidgetItem(item["created_at"]))
            self.history_table.setItem(row, 2, QTableWidgetItem(" · ".join(ctx_parts) or "—"))
            best_it = QTableWidgetItem(item["best_alternative"])
            best_it.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.history_table.setItem(row, 3, best_it)
            self.history_table.setItem(row, 4, QTableWidgetItem(rules_str))

    def _restore_selected_history(self):
        row = self.history_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Выбор записи", "Выберите запись в архиве.")
            return
        eval_id = self.history_table.item(row, 0).data(Qt.UserRole)
        item = get_evaluation(eval_id)
        if not item:
            return
        for c in item.get("criteria", []):
            pct = int(round(c["weight"] * 100))
            self.current_weights[c["id"]] = pct
            if c["id"] in self.weight_spins:
                self.weight_spins[c["id"]].setValue(pct)
        self._populate_crit_table()
        self._update_summary_strip()
        self._update_weights_sum_label()

        scores = item.get("scores", {})
        for aid, crit_map in scores.items():
            for cid, vals in crit_map.items():
                for idx, val in enumerate(vals):
                    sb = self.spinboxes.get((aid, cid, idx))
                    if sb:
                        sb.setValue(int(val))
        ctx = item.get("order_context") or {}
        if "mileage" in ctx:
            self.mileage_input.setValue(int(ctx["mileage"]))
        if "work_cost" in ctx:
            self.work_cost_input.setValue(int(ctx["work_cost"]))
        if "urgency" in ctx:
            u_idx = self.urgency_combo.findData(ctx["urgency"])
            if u_idx >= 0:
                self.urgency_combo.setCurrentIndex(u_idx)
        if "budget_pref" in ctx:
            b_idx = self.budget_combo.findData(ctx["budget_pref"])
            if b_idx >= 0:
                self.budget_combo.setCurrentIndex(b_idx)

        self._update_conflict_highlights()
        self.switch_page(0)
        self.calculate(save=False)

    def _delete_selected_history(self):
        row = self.history_table.currentRow()
        if row < 0:
            return
        eval_id = self.history_table.item(row, 0).data(Qt.UserRole)
        ans = QMessageBox.question(self, "Удаление записи", f"Удалить оценку #{eval_id} из SQLite?")
        if ans == QMessageBox.Yes:
            delete_evaluation(eval_id)
            self.refresh_history_page()
            self.refresh_orders_data()

    # ---------------- Calculation & Rendering ----------------

    def _build_report_html(self, eval_result: dict) -> str:
        recommended = eval_result.get("recommended", eval_result["best"])
        rec_text = html_lib.escape(eval_result["recommendation"])
        rec_name = html_lib.escape(recommended["name"])
        consensus = eval_result.get("consensus_index", 100.0)
        margin = eval_result.get("margin", 0.0)
        conf_lvl = html_lib.escape(str(eval_result.get("confidence_level", "—")))

        html = f"""
        <div style="font-family: 'Segoe UI', sans-serif; line-height: 1.45;">
            <div style="background-color: #f6efe4; border: 1px solid #f59e0b; border-radius: 6px; padding: 10px 12px; margin-bottom: 10px;">
                <div style="font-weight: 700; color: #92400e; font-size: 13px; margin-bottom: 4px;">
                    Заключение экспертной системы
                </div>
                <div style="color: #1e293b; font-size: 12px;">{rec_text}</div>
            </div>

            <div style="font-size: 12px; color: #334155; margin-bottom: 10px;">
                <b>Согласованность комиссии:</b> {consensus}% &nbsp;|&nbsp;
                <b>Отрыв лидера:</b> +{margin} &nbsp;|&nbsp;
                <b>Уверенность:</b> {conf_lvl}
            </div>

            <div style="font-weight: 700; color: #0f172a; font-size: 12px; margin-bottom: 4px;">
                Обоснование по критериям (рекомендация — {rec_name}):
            </div>
            <ul style="margin-top: 2px; margin-bottom: 10px; padding-left: 18px; color: #334155;">
        """
        for _, b in recommended["breakdown"].items():
            warn = f" <span style='color:#b91c1c;font-weight:600;'>[разброс Δ{b['spread']}]</span>" if b.get("conflict") else ""
            html += (
                f"<li style='margin-bottom: 3px;'><b>{html_lib.escape(b['name'])}</b> "
                f"(вес {int(round(b['weight'] * 100))}%): "
                f"оценки <code>{b['expert_scores']}</code> → ср. <b>{b['avg']}</b> "
                f"(σ={b.get('std', 0)}) → вклад <b>{b['weighted']}</b>{warn}</li>"
            )

        html += """
            </ul>
            <div style="font-weight: 700; color: #0f172a; font-size: 12px; margin-bottom: 4px;">
                Сработавшие продукционные правила «ЕСЛИ–ТО»:
            </div>
            <ul style="margin-top: 2px; padding-left: 18px; color: #334155;">
        """
        for tr in eval_result["triggered_rules"]:
            html += (
                f"<li style='margin-bottom: 5px;'><span style='color:#b45309; font-weight:600;'>"
                f"{html_lib.escape(tr['rule'])}</span><br>"
                f"<span style='color:#475569;'>→ {html_lib.escape(tr['action'])}</span></li>"
            )
        html += "</ul></div>"
        return html

    def calculate(self, save: bool = True):
        scores_data = {}
        for alt in ALTERNATIVES:
            aid = alt["id"]
            scores_data[aid] = {}
            for crit in CRITERIA:
                cid = crit["id"]
                scores_data[aid][cid] = [
                    self.spinboxes[(aid, cid, exp_idx)].value()
                    for exp_idx in range(3)
                ]

        order = self.order_combo.currentData()
        context = {
            "mileage": self.mileage_input.value(),
            "work_cost": self.work_cost_input.value(),
            "urgency": self.urgency_combo.currentData(),
            "budget_pref": self.budget_combo.currentData(),
        }
        if order:
            context["order_id"] = order["id"]
            context["order_label"] = f"#{order['id']} · {order['car']}"

        custom_weights = {cid: pct / 100.0 for cid, pct in self.current_weights.items()}
        eval_result = evaluate_alternatives(scores_data, context, save=save, custom_weights=custom_weights)
        self.last_eval_result = eval_result
        results = eval_result["results"]
        recommended = eval_result.get("recommended", eval_result["best"])
        rule1_override = eval_result.get("rule1_override", False)

        if save and eval_result.get("eval_id") is not None:
            self.db_badge.setText(f"SQLite · Запись #{eval_result['eval_id']}")
            self.db_badge.setStyleSheet(
                "background-color: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; "
                "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
            self.refresh_history_page()
        else:
            self.db_badge.setText("Предпросмотр · нажмите «Рассчитать» для сохранения")
            self.db_badge.setStyleSheet(
                "background-color: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; "
                "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )

        self.res_table.setRowCount(len(results))
        for row, r in enumerate(results):
            self.res_table.setRowHeight(row, 42)
            is_rec = r["id"] == recommended["id"]

            rank_item = QTableWidgetItem(f"#{r['rank']}")
            rank_item.setTextAlignment(Qt.AlignCenter)
            rank_item.setFont(QFont("Consolas", 10, QFont.Bold))

            name_item = QTableWidgetItem(r["name"])
            if is_rec:
                name_item.setFont(QFont("Segoe UI", 10, QFont.Bold))

            score_item = QTableWidgetItem(f"{r['total_score']} / 10.0")
            score_item.setTextAlignment(Qt.AlignCenter)
            score_item.setFont(QFont("Consolas", 10, QFont.Bold))

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(round(r["total_score"] * 10)))
            bar.setFormat(f"{r['total_score']}")
            bar.setProperty("recommended", "true" if is_rec else "false")
            bar.style().unpolish(bar)
            bar.style().polish(bar)

            if is_rec:
                status_text = "Рекомендовано (Правило 1)" if rule1_override else "Рекомендовано"
            else:
                status_text = "Альтернатива"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignCenter)

            if is_rec:
                for it in (rank_item, name_item, score_item, status_item):
                    it.setBackground(QColor("#f6efe4"))
                status_item.setForeground(QColor("#b45309"))
                status_item.setFont(QFont("Segoe UI", 10, QFont.Bold))
            else:
                status_item.setForeground(QColor("#64748b"))

            self.res_table.setItem(row, 0, rank_item)
            self.res_table.setItem(row, 1, name_item)
            self.res_table.setItem(row, 2, score_item)
            self.res_table.setCellWidget(row, 3, bar)
            self.res_table.setItem(row, 4, status_item)

        self.rec_output.setHtml(self._build_report_html(eval_result))
        self._update_apply_btn_state()

    def apply_current_eval_to_order(self):
        order = self.order_combo.currentData()
        if not order or not self.last_eval_result or not self.last_eval_result.get("eval_id"):
            return
        updated = apply_evaluation_to_order(order["id"], self.last_eval_result["eval_id"])
        if updated:
            QMessageBox.information(
                self,
                "Применено к заказ-наряду",
                f"Стратегия «{updated['budget_level']}» (оценка #{self.last_eval_result['eval_id']}) "
                f"применена к заказу #{updated['id']}.",
            )
            self.refresh_orders_data()

    def export_pdf_to_path(self, file_path: str):
        if not self.last_eval_result:
            self.calculate(save=False)
        res = self.last_eval_result
        rows_html = "".join(
            f"<tr><td>#{r['rank']}</td><td>{html_lib.escape(r['name'])}</td>"
            f"<td align='right'>{r['total_score']} / 10.0</td></tr>"
            for r in res["results"]
        )
        doc_html = f"""
        <h2 style='margin-bottom:2px;'>AutoService Manager — Заключение СППР</h2>
        <p style='color:#475569;font-size:11px;margin-top:0;'>
            Дата: {html_lib.escape(res['created_at'])} | Запись SQLite: #{res['eval_id'] or 'предпросмотр'}
        </p>
        <table border='1' cellspacing='0' cellpadding='6' width='100%' style='border-collapse:collapse;margin-bottom:12px;'>
            <tr style='background:#f1f5f9;'><th>Ранг</th><th>Альтернатива</th><th align='right'>Итоговый балл</th></tr>
            {rows_html}
        </table>
        {self._build_report_html(res)}
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(file_path)
        doc = QTextDocument()
        doc.setHtml(doc_html)
        doc.print_(printer)

    def export_pdf(self):
        default_name = f"autoservice_sppr_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт в PDF", default_name, "PDF Files (*.pdf)")
        if not path:
            return
        try:
            self.export_pdf_to_path(path)
            QMessageBox.information(self, "Экспорт завершён", f"Отчёт успешно сохранён:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка экспорта PDF", str(exc))

    def show_history(self):
        dlg = HistoryDialog(self)
        dlg.exec()

    # ---------------- AHP, Rules & Live Auto-Sync ----------------

    def _recalc_ahp(self):
        if not self.ahp_combos:
            return
        pairwise = {k: cb.currentData() for k, cb in self.ahp_combos.items()}
        res = compute_ahp_weights(pairwise)
        self.last_ahp_result = res
        w_pct = res["weights_pct"]
        self.ahp_summary_lbl.setText(
            f"Веса МАИ: Стоимость {w_pct['cost']}%  |  Надёжность {w_pct['reliability']}%  |  "
            f"Скорость {w_pct['speed']}%  |  Безопасность {w_pct['compatibility']}%   •   "
            f"λmax = {res['lambda_max']}  |  CI = {res['ci']}  |  CR = {res['cr_pct']}%"
        )
        if res["is_consistent"]:
            self.ahp_cr_lbl.setText(f"CR: {res['cr_pct']}% · Согласовано (<10%)")
            self.ahp_cr_lbl.setStyleSheet(
                "background:#ecfdf5;color:#065f46;border:1px solid #a7f3d0;border-radius:4px;padding:3px 9px;font-weight:600;"
            )
        else:
            self.ahp_cr_lbl.setText(f"CR: {res['cr_pct']}% · Несогласовано (≥10%)")
            self.ahp_cr_lbl.setStyleSheet(
                "background:#fef2f2;color:#b91c1c;border:1px solid #fecaca;border-radius:4px;padding:3px 9px;font-weight:600;"
            )

    def apply_ahp_weights(self):
        if not self.last_ahp_result:
            self._recalc_ahp()
        for cid, pct in self.last_ahp_result["weights_pct"].items():
            self.current_weights[cid] = pct
            if cid in self.weight_spins:
                self.weight_spins[cid].setValue(pct)
        self._update_weights_sum_label()
        self._populate_crit_table()
        self._update_summary_strip()
        self.switch_page(0)
        self.calculate(save=False)

    def _load_rules_into_ui(self):
        cfg = get_rules_config()
        for k, widget in self.rule_spins.items():
            if k in cfg:
                widget.setValue(cfg[k])

    def _save_rules_from_ui(self):
        updates = {k: widget.value() for k, widget in self.rule_spins.items()}
        update_rules_config(updates)
        self._last_fingerprint = get_db_fingerprint()
        self.calculate(save=False)
        QMessageBox.information(self, "Сохранено", "Пороги продукционных правил обновлены в SQLite.")

    def toggle_auto_sync(self):
        if self.sync_timer.isActive():
            self.sync_timer.stop()
            self.sync_btn.setText("Автосинхр.: ВЫКЛ")
            self.sync_lbl.setText("● Синхр.: пауза")
            self.sync_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 600;")
        else:
            self.sync_timer.start()
            self.sync_btn.setText("Автосинхр.: ВКЛ")
            self.sync_lbl.setText("● Синхр.: активна")
            self.sync_lbl.setStyleSheet("color: #86efac; font-size: 11px; font-weight: 600;")
            self._poll_db_sync()

    def _poll_db_sync(self):
        try:
            fp = get_db_fingerprint()
        except Exception:
            return
        if fp == self._last_fingerprint:
            return
        old_fp = self._last_fingerprint
        self._last_fingerprint = fp
        if fp["orders_sig"] != old_fp["orders_sig"]:
            self.refresh_orders_data()
        if fp["evals_sig"] != old_fp["evals_sig"]:
            self.refresh_history_page()
        if fp["rules_sig"] != old_fp["rules_sig"]:
            self._load_rules_into_ui()
        if fp.get("support_sig") != old_fp.get("support_sig"):
            self.refresh_support_page()
        if fp.get("ai_sig") != old_fp.get("ai_sig"):
            self._update_ai_status_badge()
        stamp = datetime.now().strftime("%H:%M:%S")
        self.sync_lbl.setText(f"● Синхр. {stamp}")
        self.sync_lbl.setStyleSheet("color: #86efac; font-size: 11px; font-weight: 600;")

    def _update_ai_status_badge(self):
        if not hasattr(self, "ai_status_badge"):
            return
        cfg = get_ai_config(mask_key=True)
        if cfg["has_api_key"]:
            self.ai_status_badge.setText(f"Gemini · {cfg['model']}")
            self.ai_status_badge.setStyleSheet(
                "background:#ecfdf5;color:#065f46;border:1px solid #a7f3d0;border-radius:4px;padding:4px 9px;font-size:11px;font-weight:600;"
            )
        else:
            self.ai_status_badge.setText("Ключ не найден (.env)")
            self.ai_status_badge.setStyleSheet(
                "background:#fffbeb;color:#92400e;border:1px solid #fcd34d;border-radius:4px;padding:4px 9px;font-size:11px;font-weight:600;"
            )

    def _open_ai_config_dialog(self):
        dlg = AiConfigDialog(self)
        if dlg.exec():
            self._last_fingerprint = get_db_fingerprint()
            self._update_ai_status_badge()
            self.refresh_support_page()

    def _format_support_md(self, raw: str) -> str:
        safe = html_lib.escape(raw or "")
        safe = re.sub(r"`([^`]+)`", r"<code style='background:#e2e8f0;padding:1px 4px;border-radius:3px;'>\1</code>", safe)
        safe = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", safe)
        safe = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", safe)
        return safe.replace("\n", "<br>")

    def refresh_support_page(self):
        if not hasattr(self, "support_output"):
            return
        msgs = list_support_messages(scope="admin")
        if not msgs:
            cfg = get_ai_config(mask_key=True)
            intro = (
                f"Подключена модель <b>{html_lib.escape(cfg['model'])}</b> с доступом к живым данным SQLite. "
                "Задайте любой ситуативный вопрос по заказам, клиентам, диагностике или СППР."
                if cfg["has_api_key"]
                else "Для работы полноценной нейросети нажмите <b>«Настройки Gemini»</b> и вставьте бесплатный API-ключ из Google AI Studio."
            )
            self.support_output.setHtml(
                "<div style='font-family:Segoe UI,sans-serif;padding:8px;color:#334155;'>"
                f"<b>Здравствуйте! Я ИИ-помощник службы поддержки AutoService Manager.</b><br><br>{intro}"
                "</div>"
            )
            return
        blocks = []
        for m in msgs:
            is_user = m["role"] == "user"
            bg = "#fef3c7" if is_user else "#f8f9fb"
            bd = "#f59e0b" if is_user else "#e2e8f0"
            src = str(m.get("source") or "")
            if is_user:
                who = "Вы"
            elif src.startswith("gemini:"):
                who = f"Gemini · {src[7:]}"
            elif src == "unconfigured":
                who = "Настройка"
            elif src == "error":
                who = "Ошибка"
            else:
                who = "ИИ-Поддержка"
            blocks.append(
                f"<div style='background:{bg};border:1px solid {bd};border-radius:6px;"
                f"padding:8px 12px;margin-bottom:8px;font-family:Segoe UI,sans-serif;font-size:12px;'>"
                f"<div style='font-size:10px;color:#64748b;margin-bottom:3px;'><b>{html_lib.escape(who)}</b> · {html_lib.escape(m['created_at'])}</div>"
                f"<div style='color:#0f172a;line-height:1.45;'>{self._format_support_md(m['text'])}</div>"
                f"</div>"
            )
        self.support_output.setHtml("".join(blocks))
        sb = self.support_output.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _send_support_message(self, preset_text: str = None, async_mode: bool = True):
        text = (preset_text if preset_text is not None else self.support_input.text()).strip()
        if not text:
            return
        if preset_text is None:
            self.support_input.clear()
        if not async_mode:
            generate_support_reply(text, current_role="admin", scope="admin")
            self._last_fingerprint = get_db_fingerprint()
            self.refresh_support_page()
            return
        if self._support_worker and self._support_worker.isRunning():
            return
        self.support_send_btn.setEnabled(False)
        self.support_send_btn.setText("Думаю...")
        self._support_worker = SupportWorker(text, role="admin", parent=self)
        self._support_worker.finished_signal.connect(self._on_support_reply_done)
        self._support_worker.error_signal.connect(self._on_support_reply_err)
        self._support_worker.start()

    def _on_support_reply_done(self, _res: dict):
        self.support_send_btn.setEnabled(True)
        self.support_send_btn.setText("Отправить")
        self._last_fingerprint = get_db_fingerprint()
        self.refresh_support_page()

    def _on_support_reply_err(self, err: str):
        self.support_send_btn.setEnabled(True)
        self.support_send_btn.setText("Отправить")
        QMessageBox.warning(self, "Ошибка Gemini AI", err)
        self.refresh_support_page()

    def _clear_support_chat(self):
        if QMessageBox.question(self, "Очистить чат", "Удалить историю переписки ИИ-поддержки из SQLite?") == QMessageBox.Yes:
            clear_support_messages(scope="admin")
            self._last_fingerprint = get_db_fingerprint()
            self.refresh_support_page()

    def closeEvent(self, event):
        if hasattr(self, "sync_timer") and self.sync_timer.isActive():
            self.sync_timer.stop()
        if self._support_worker and self._support_worker.isRunning():
            self._support_worker.wait(2000)
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ExpertSystemWindow()
    window.show()
    sys.exit(app.exec())
