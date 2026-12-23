import hashlib
import hmac
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("AUTOSERVICE_DB_PATH") or (BASE_DIR / "autoservice_expert.db"))
LOG_DIR = BASE_DIR / "logs"
BACKUP_DIR = BASE_DIR / "backups"
_db_initialized = False
_logger_configured = False

ROLE_PERMS: dict[str, set[str]] = {
    "admin": {
        "orders:read",
        "orders:write",
        "orders:status",
        "orders:delete",
        "orders:restore",
        "sppr:evaluate",
        "sppr:config",
        "sppr:delete",
        "pricelist:write",
        "masters:write",
        "audit:read",
        "backup:write",
        "auth:pin",
        "settings:write",
        "users:write",
    },
    "reception": {
        "orders:read",
        "orders:write",
        "orders:status",
        "sppr:evaluate",
    },
    "mechanic": {
        "orders:read",
        "orders:status",
        "sppr:evaluate",
    },
}

SEED_ORDERS = [
    {
        "id": 1001,
        "client": "Александр Коваленко",
        "phone": "+7 701 234-56-78",
        "car": "Toyota Camry XV50 · 2014",
        "plate": "247 KOA 02",
        "vin": "JTMBF3HK183218746",
        "mileage": 186420,
        "master": "Дмитрий Волков",
        "budget_level": "A · Оригинальные детали",
        "status": "В работе",
        "work_description": "Замена передних тормозных дисков",
        "work_cost": 35000,
        "parts_description": "Диски и колодки",
        "parts_cost": 50000,
        "total": 85000,
        "deadline": "2-3 д",
        "created_at": "29.10.2026, 09:15",
    },
    {
        "id": 1002,
        "client": "Елена Трофимова",
        "phone": "+7 702 345-67-89",
        "car": "Hyundai Sonata LF · 2017",
        "plate": "638 AKN 02",
        "vin": "KMHEC41DBHA345678",
        "mileage": 142850,
        "master": "Руслан Алиев",
        "budget_level": "A · Оригинальные детали",
        "status": "В работе",
        "work_description": "Замена масла и фильтров",
        "work_cost": 15000,
        "parts_description": "Масло, фильтры масляный и воздушный",
        "parts_cost": 50800,
        "total": 65800,
        "deadline": "1.5-2 ч",
        "created_at": "29.10.2026, 09:40",
    },
    {
        "id": 1003,
        "client": "Марат Садыков",
        "phone": "+7 705 456-78-90",
        "car": "Kia K5 DL3 · 2021",
        "plate": "392 85A 02",
        "vin": "KNAGM4A76MA123456",
        "mileage": 78630,
        "master": "Дмитрий Волков",
        "budget_level": "B · Проверенные аналоги",
        "status": "Ожидает запчасти",
        "work_description": "Замена ступичного подшипника",
        "work_cost": 25000,
        "parts_description": "Подшипник ступичный передний",
        "parts_cost": 85800,
        "total": 110800,
        "deadline": "4-5 д",
        "created_at": "29.10.2026, 10:05",
    },
    {
        "id": 1004,
        "client": "Ольга Кравцова",
        "phone": "+7 707 167-89-01",
        "car": "Volkswagen Polo · 2016",
        "plate": "536 AKM 02",
        "vin": "WVWZZZ6RZHY654321",
        "mileage": 124200,
        "master": "Руслан Алиев",
        "budget_level": "C · Базовый ремонт",
        "status": "Диагностика",
        "work_description": "Диагностика двигателя",
        "work_cost": 8000,
        "parts_description": "",
        "parts_cost": 37800,
        "total": 45800,
        "deadline": "1-2 д",
        "created_at": "29.10.2026, 10:30",
    },
    {
        "id": 1005,
        "client": "Армен Оганян",
        "phone": "+7 706 678-90-12",
        "car": "Škoda Octavia A7 · 2015",
        "plate": "184 KCA 02",
        "vin": "TMBAG7NE5F0987654",
        "mileage": 203180,
        "master": "Дмитрий Волков",
        "budget_level": "C · Базовый ремонт",
        "status": "Диагностика",
        "work_description": "Проверка ходовой части",
        "work_cost": 10000,
        "parts_description": "Сайлентблоки, втулки стабилизатора",
        "parts_cost": 45800,
        "total": 55800,
        "deadline": "1-2 д",
        "created_at": "29.10.2026, 11:00",
    },
]

SEED_PRICELIST = [
    {"category": "Тормозная система", "name": "Замена передних тормозных дисков и колодок", "work_cost": 25000, "part_a_cost": 92000, "part_b_cost": 54000, "part_c_cost": 31000, "duration": "2–3 ч", "parts_hint": "Диски (2 шт.), комплект колодок", "stock_a": 1, "stock_b": 5, "stock_c": 8},
    {"category": "Тормозная система", "name": "Замена задних тормозных колодок", "work_cost": 12000, "part_a_cost": 34000, "part_b_cost": 19500, "part_c_cost": 11000, "duration": "1–1.5 ч", "parts_hint": "Комплект задних колодок", "stock_a": 2, "stock_b": 8, "stock_c": 10},
    {"category": "Тормозная система", "name": "Замена тормозной жидкости с прокачкой", "work_cost": 9000, "part_a_cost": 12000, "part_b_cost": 7500, "part_c_cost": 4500, "duration": "1 ч", "parts_hint": "Тормозная жидкость DOT-4 (1 л)", "stock_a": 6, "stock_b": 12, "stock_c": 10},
    {"category": "Ходовая часть", "name": "Замена ступичного подшипника (одна ось)", "work_cost": 25000, "part_a_cost": 96000, "part_b_cost": 58000, "part_c_cost": 32000, "duration": "2–3 ч", "parts_hint": "Подшипник ступицы, стопорное кольцо", "stock_a": 0, "stock_b": 4, "stock_c": 6},
    {"category": "Ходовая часть", "name": "Замена сайлентблоков и втулок стабилизатора", "work_cost": 28000, "part_a_cost": 68000, "part_b_cost": 42000, "part_c_cost": 22000, "duration": "3–4 ч", "parts_hint": "Сайлентблоки рычагов, втулки", "stock_a": 1, "stock_b": 6, "stock_c": 7},
    {"category": "Ходовая часть", "name": "Замена передних амортизаторов (пара)", "work_cost": 30000, "part_a_cost": 135000, "part_b_cost": 78000, "part_c_cost": 46000, "duration": "3–4 ч", "parts_hint": "Амортизаторы (2 шт.), пыльники, отбойники", "stock_a": 0, "stock_b": 3, "stock_c": 4},
    {"category": "Плановое ТО", "name": "Замена масла ДВС и фильтров (базовое ТО)", "work_cost": 15000, "part_a_cost": 52000, "part_b_cost": 34000, "part_c_cost": 21000, "duration": "1–1.5 ч", "parts_hint": "Моторное масло 5W-30, масляный и воздушный фильтры", "stock_a": 5, "stock_b": 14, "stock_c": 10},
    {"category": "Плановое ТО", "name": "Замена свечей зажигания (комплект 4 шт.)", "work_cost": 10000, "part_a_cost": 48000, "part_b_cost": 28000, "part_c_cost": 14000, "duration": "1 ч", "parts_hint": "Свечи зажигания иридиевые/стандарт", "stock_a": 3, "stock_b": 9, "stock_c": 12},
    {"category": "Плановое ТО", "name": "Замена фильтра салона и антибактериальная обработка", "work_cost": 7000, "part_a_cost": 16000, "part_b_cost": 9500, "part_c_cost": 5000, "duration": "0.5–1 ч", "parts_hint": "Салонный угольный фильтр", "stock_a": 4, "stock_b": 10, "stock_c": 15},
    {"category": "Двигатель и электрика", "name": "Компьютерная диагностика двигателя и датчиков", "work_cost": 8000, "part_a_cost": 0, "part_b_cost": 0, "part_c_cost": 0, "duration": "0.5–1 ч", "parts_hint": "Считывание кодов ошибок OBD-II, отчёт", "stock_a": 99, "stock_b": 99, "stock_c": 99},
    {"category": "Двигатель и электрика", "name": "Замена комплекта ремня ГРМ и помпы", "work_cost": 55000, "part_a_cost": 145000, "part_b_cost": 89000, "part_c_cost": 52000, "duration": "4–6 ч", "parts_hint": "Ремень ГРМ, ролики, помпа охлаждения", "stock_a": 0, "stock_b": 2, "stock_c": 3},
    {"category": "Двигатель и электрика", "name": "Замена аккумулятора (АКБ 60–75 Ah)", "work_cost": 5000, "part_a_cost": 65000, "part_b_cost": 44000, "part_c_cost": 29000, "duration": "0.5 ч", "parts_hint": "Аккумуляторная батарея с гарантией", "stock_a": 2, "stock_b": 5, "stock_c": 6},
]

SEED_MASTERS = [
    {"name": "Дмитрий Волков", "specialty": "Старший механик", "phone": "+7 701 111-22-33"},
    {"name": "Руслан Алиев", "specialty": "Мастер-диагност", "phone": "+7 702 222-33-44"},
    {"name": "Алексей Ким", "specialty": "Мастер-приёмщик", "phone": "+7 705 333-44-55"},
]

DEFAULT_RULES_CONFIG = {
    "rule1_mileage": 150000,
    "rule3_work_cost": 35000,
    "rule4_score_diff": 1.2,
    "rule6_high_score": 8.0,
    "rule8_min_consensus": 70.0,
}

DEFAULT_AI_CONFIG = {
    "api_key": "",
    "model": "gemini-3.5-flash-lite",
    "temperature": 0.4,
    "system_note": "СТО AutoService Manager (г. Алматы, график 09:00–19:00, валюта — тенге ₸). Отвечай вежливо, профессионально и по делу.",
}

DEFAULT_APP_SETTINGS = {
    "company_name": "AutoService Manager",
    "company_city": "г. Алматы",
    "company_address": "ул. Толе би, 189",
    "company_phone": "+7 (727) 355-44-22",
    "company_bin": "БИН 210540012345",
    "work_hours": "09:00–19:00",
    "currency_symbol": "₸",
    "hourly_rate": 12000,
    "default_warranty_days": 30,
    "print_footer": "Гарантия на выполненные работы 30 дней. Претензии по комплектации принимаются при выдаче автомобиля.",
    "require_login": False,
    "session_timeout_hours": 24,
    "default_page_size": 10,
    "auto_backup_keep": 10,
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from": "noreply@autoservice.kz",
    "smtp_use_tls": True,
}


def validate_email_address(email: str) -> str:
    clean = str(email or "").strip().lower()
    if not clean or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", clean):
        raise ValueError("Некорректный формат электронной почты")
    return clean

_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ә": "a", "і": "i", "ң": "n", "ғ": "g", "ү": "u", "ұ": "u",
    "қ": "k", "ө": "o", "һ": "h",
}


def _slugify_username(name: str, existing: set[str]) -> str:
    raw = (name or "").strip().lower()
    translit = "".join(_CYR_TO_LAT.get(ch, ch) for ch in raw)
    slug = re.sub(r"[^a-z0-9]+", "_", translit).strip("_")
    if len(slug) < 3:
        slug = "user"
    slug = slug[:28]
    candidate = slug
    idx = 2
    while candidate in existing:
        candidate = f"{slug}_{idx}"
        idx += 1
    return candidate


def _make_avatar(name: str) -> str:
    parts = [p for p in re.split(r"\s+", (name or "").strip()) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return "US"


def get_logger(name: str = "autoservice") -> logging.Logger:
    global _logger_configured
    if not _logger_configured:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        root_logger = logging.getLogger("autoservice")
        root_logger.setLevel(logging.INFO)
        if not root_logger.handlers:
            fh = RotatingFileHandler(
                LOG_DIR / "app.log",
                maxBytes=1_000_000,
                backupCount=3,
                encoding="utf-8",
            )
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
            root_logger.addHandler(fh)
        _logger_configured = True
    return logging.getLogger(f"autoservice.{name}")


def install_excepthook(app_name: str = "app") -> None:
    logger = get_logger(app_name)

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = _hook


def is_db_in_onedrive() -> bool:
    return "onedrive" in str(DB_PATH).lower()


def _parse_created_iso(created_at: str) -> str:
    raw = str(created_at or "").strip()
    for fmt in ("%d.%m.%Y, %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:
            continue
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _hash_pin(pin: str, salt: Optional[str] = None) -> tuple[str, str]:
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), 100_000
    ).hex()
    return digest, salt_hex


def _verify_pin(pin: str, pin_hash: str, pin_salt: str) -> bool:
    if not pin_hash or not pin_salt:
        return True
    calc, _ = _hash_pin(pin, pin_salt)
    return hmac.compare_digest(calc, pin_hash)


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(force: bool = False) -> None:
    global _db_initialized
    if _db_initialized and not force:
        return
    with _get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS evaluations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                order_context TEXT,
                criteria_json TEXT,
                scores_json TEXT,
                results_json TEXT,
                best_alternative TEXT,
                recommendation TEXT,
                triggered_rules_json TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client TEXT NOT NULL,
                phone TEXT NOT NULL,
                car TEXT NOT NULL,
                plate TEXT NOT NULL,
                vin TEXT NOT NULL,
                mileage INTEGER NOT NULL,
                master TEXT NOT NULL,
                budget_level TEXT NOT NULL,
                status TEXT NOT NULL,
                work_description TEXT NOT NULL,
                work_cost INTEGER NOT NULL DEFAULT 0,
                parts_description TEXT NOT NULL DEFAULT '',
                parts_cost INTEGER NOT NULL DEFAULT 0,
                total INTEGER NOT NULL DEFAULT 0,
                deadline TEXT NOT NULL DEFAULT '—',
                created_at TEXT NOT NULL,
                last_eval_id INTEGER DEFAULT NULL,
                created_iso TEXT DEFAULT NULL,
                closed_at TEXT DEFAULT NULL,
                payment_method TEXT NOT NULL DEFAULT 'Не оплачен',
                paid_amount INTEGER NOT NULL DEFAULT 0,
                discount_pct REAL NOT NULL DEFAULT 0.0,
                deleted_at TEXT DEFAULT NULL
            )
        """)
        order_cols = {row["name"] for row in c.execute("PRAGMA table_info(orders)").fetchall()}
        migrations_orders = [
            ("last_eval_id", "INTEGER DEFAULT NULL"),
            ("created_iso", "TEXT DEFAULT NULL"),
            ("closed_at", "TEXT DEFAULT NULL"),
            ("payment_method", "TEXT NOT NULL DEFAULT 'Не оплачен'"),
            ("paid_amount", "INTEGER NOT NULL DEFAULT 0"),
            ("discount_pct", "REAL NOT NULL DEFAULT 0.0"),
            ("deleted_at", "TEXT DEFAULT NULL"),
        ]
        for col_name, col_def in migrations_orders:
            if col_name not in order_cols:
                c.execute(f"ALTER TABLE orders ADD COLUMN {col_name} {col_def}")

        c.execute("""
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                item_type TEXT NOT NULL,
                description TEXT NOT NULL,
                qty REAL NOT NULL DEFAULT 1,
                unit_price INTEGER NOT NULL DEFAULT 0,
                total_price INTEGER NOT NULL DEFAULT 0,
                sku TEXT NOT NULL DEFAULT ''
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS pricelist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                work_cost INTEGER NOT NULL DEFAULT 0,
                part_a_cost INTEGER NOT NULL DEFAULT 0,
                part_b_cost INTEGER NOT NULL DEFAULT 0,
                part_c_cost INTEGER NOT NULL DEFAULT 0,
                duration TEXT NOT NULL DEFAULT '—',
                parts_hint TEXT NOT NULL DEFAULT '',
                stock_a INTEGER NOT NULL DEFAULT 2,
                stock_b INTEGER NOT NULL DEFAULT 6,
                stock_c INTEGER NOT NULL DEFAULT 8
            )
        """)
        price_cols = {row["name"] for row in c.execute("PRAGMA table_info(pricelist)").fetchall()}
        for col_name, default_val in (("stock_a", 2), ("stock_b", 6), ("stock_c", 8)):
            if col_name not in price_cols:
                c.execute(f"ALTER TABLE pricelist ADD COLUMN {col_name} INTEGER NOT NULL DEFAULT {default_val}")

        c.execute("""
            CREATE TABLE IF NOT EXISTS masters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                specialty TEXT NOT NULL DEFAULT 'Механик',
                phone TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS rules_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        for rk, rv in DEFAULT_RULES_CONFIG.items():
            c.execute(
                "INSERT OR IGNORE INTO rules_config (key, value) VALUES (?, ?)",
                (rk, str(rv)),
            )

        c.execute("""
            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                actions_json TEXT NOT NULL DEFAULT '[]',
                source TEXT NOT NULL DEFAULT 'gemini',
                created_at TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'admin'
            )
        """)
        sup_cols = {row["name"] for row in c.execute("PRAGMA table_info(support_messages)").fetchall()}
        if "scope" not in sup_cols:
            c.execute("ALTER TABLE support_messages ADD COLUMN scope TEXT NOT NULL DEFAULT 'admin'")

        c.execute("""
            CREATE TABLE IF NOT EXISTS ai_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        for ak, av in DEFAULT_AI_CONFIG.items():
            c.execute(
                "INSERT OR IGNORE INTO ai_config (key, value) VALUES (?, ?)",
                (ak, str(av)),
            )
        c.execute(
            "UPDATE ai_config SET value = 'gemini-3.5-flash-lite' "
            "WHERE key = 'model' AND value IN ('gemini-2.5-flash', 'gemini-2.0-flash')"
        )

        c.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        for sk, sv in DEFAULT_APP_SETTINGS.items():
            val_str = ("1" if sv else "0") if isinstance(sv, bool) else str(sv)
            c.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                (sk, val_str),
            )

        # Users table with per-user username & master_id (migrate legacy role-PK schema idempotently)
        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        users_exists = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if not users_exists:
            c.execute("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    role TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    avatar TEXT NOT NULL,
                    pin_hash TEXT NOT NULL DEFAULT '',
                    pin_salt TEXT NOT NULL DEFAULT '',
                    master_id INTEGER,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT ''
                )
            """)
        else:
            u_cols = {r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()}
            if "username" not in u_cols:
                legacy_rows = c.execute(
                    "SELECT role, display_name, avatar, pin_hash, pin_salt FROM users"
                ).fetchall()
                c.execute("""
                    CREATE TABLE users_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        role TEXT NOT NULL,
                        display_name TEXT NOT NULL,
                        avatar TEXT NOT NULL,
                        pin_hash TEXT NOT NULL DEFAULT '',
                        pin_salt TEXT NOT NULL DEFAULT '',
                        master_id INTEGER,
                        active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL DEFAULT ''
                    )
                """)
                used_un: set[str] = set()
                # Preserve predictable order: admin, reception, mechanic first
                order_map = {"admin": 0, "reception": 1, "mechanic": 2}
                sorted_legacy = sorted(legacy_rows, key=lambda r: order_map.get(r["role"], 99))
                for r in sorted_legacy:
                    base_un = r["role"] if r["role"] in ("admin", "reception", "mechanic") else _slugify_username(r["display_name"], used_un)
                    un = base_un
                    idx = 2
                    while un in used_un:
                        un = f"{base_un}_{idx}"
                        idx += 1
                    used_un.add(un)
                    c.execute(
                        "INSERT INTO users_new (username, role, display_name, avatar, pin_hash, pin_salt, master_id, active, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, NULL, 1, ?)",
                        (un, r["role"], r["display_name"], r["avatar"], r["pin_hash"] or "", r["pin_salt"] or "", now_iso),
                    )
                c.execute("DROP TABLE users")
                c.execute("ALTER TABLE users_new RENAME TO users")

        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            admin_hash, admin_salt = _hash_pin(os.environ.get("AUTOSERVICE_ADMIN_PIN", "1234"))
            c.executemany(
                "INSERT INTO users (username, role, display_name, avatar, pin_hash, pin_salt, master_id, active, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, NULL, 1, ?)",
                [
                    ("admin", "admin", "Руководитель СТО", "АД", admin_hash, admin_salt, now_iso),
                    ("reception", "reception", "Алексей Ким", "АК", "", "", now_iso),
                    ("mechanic", "mechanic", "Дмитрий Волков", "ДВ", "", "", now_iso),
                ],
            )

        u_cols_post = {r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()}
        if "email" not in u_cols_post:
            c.execute("ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        for uname, default_email in (
            ("admin", "admin@autoservice.kz"),
            ("reception", "reception@autoservice.kz"),
            ("mechanic", "d.volkov@autoservice.kz"),
            ("ruslan_aliev", "r.aliev@autoservice.kz"),
        ):
            c.execute(
                "UPDATE users SET email = ? WHERE username = ? AND (email IS NULL OR email = '')",
                (default_email, uname),
            )

        c.execute("""
            CREATE TABLE IF NOT EXISTS password_reset_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                email TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                code_salt TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS email_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                report_type TEXT NOT NULL,
                body_preview TEXT NOT NULL,
                status TEXT NOT NULL,
                delivery_mode TEXT NOT NULL,
                error_message TEXT NOT NULL DEFAULT '',
                actor_name TEXT NOT NULL DEFAULT ''
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                user_id INTEGER
            )
        """)
        s_cols = {r[1] for r in c.execute("PRAGMA table_info(sessions)").fetchall()}
        if "user_id" not in s_cols:
            c.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER")

        c.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                actor_name TEXT NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}'
            )
        """)

        # Indexes
        c.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_orders_master ON orders(master)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_orders_deleted ON orders(deleted_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_orders_created_iso ON orders(created_iso)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_order_items_oid ON order_items(order_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_evaluations_created ON evaluations(created_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_support_scope ON support_messages(scope)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_users_master ON users(master_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")

        # Seed orders if empty
        if c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            c.executemany("""
                INSERT INTO orders (
                    id, client, phone, car, plate, vin, mileage, master,
                    budget_level, status, work_description, work_cost,
                    parts_description, parts_cost, total, deadline, created_at
                ) VALUES (
                    :id, :client, :phone, :car, :plate, :vin, :mileage, :master,
                    :budget_level, :status, :work_description, :work_cost,
                    :parts_description, :parts_cost, :total, :deadline, :created_at
                )
            """, SEED_ORDERS)

        # Backfill created_iso for existing orders
        no_iso = c.execute("SELECT id, created_at FROM orders WHERE created_iso IS NULL OR created_iso = ''").fetchall()
        for row in no_iso:
            c.execute("UPDATE orders SET created_iso = ? WHERE id = ?", (_parse_created_iso(row["created_at"]), row["id"]))

        # Backfill order_items for orders that have none yet
        order_rows = c.execute("SELECT id, work_description, work_cost, parts_description, parts_cost FROM orders").fetchall()
        for o in order_rows:
            cnt = c.execute("SELECT COUNT(*) FROM order_items WHERE order_id = ?", (o["id"],)).fetchone()[0]
            if cnt == 0:
                if o["work_description"] or o["work_cost"]:
                    c.execute(
                        "INSERT INTO order_items (order_id, item_type, description, qty, unit_price, total_price, sku) "
                        "VALUES (?, 'work', ?, 1, ?, ?, '')",
                        (o["id"], o["work_description"] or "Работы", int(o["work_cost"]), int(o["work_cost"])),
                    )
                if o["parts_description"] or o["parts_cost"]:
                    c.execute(
                        "INSERT INTO order_items (order_id, item_type, description, qty, unit_price, total_price, sku) "
                        "VALUES (?, 'part', ?, 1, ?, ?, '')",
                        (o["id"], o["parts_description"] or "Запчасти", int(o["parts_cost"]), int(o["parts_cost"])),
                    )

        # Seed pricelist if empty
        if c.execute("SELECT COUNT(*) FROM pricelist").fetchone()[0] == 0:
            c.executemany("""
                INSERT INTO pricelist (
                    category, name, work_cost, part_a_cost, part_b_cost,
                    part_c_cost, duration, parts_hint, stock_a, stock_b, stock_c
                ) VALUES (
                    :category, :name, :work_cost, :part_a_cost, :part_b_cost,
                    :part_c_cost, :duration, :parts_hint, :stock_a, :stock_b, :stock_c
                )
            """, SEED_PRICELIST)

        # Seed masters if empty
        if c.execute("SELECT COUNT(*) FROM masters").fetchone()[0] == 0:
            c.executemany(
                "INSERT INTO masters (name, specialty, phone, active) VALUES (:name, :specialty, :phone, 1)",
                SEED_MASTERS,
            )

        # Link existing users to masters by display_name and ensure active masters have user accounts
        master_rows = c.execute("SELECT id, name FROM masters WHERE active = 1 ORDER BY id ASC").fetchall()
        for mr in master_rows:
            c.execute(
                "UPDATE users SET master_id = ? WHERE master_id IS NULL AND display_name = ?",
                (mr["id"], mr["name"]),
            )
        existing_usernames = {
            r[0].lower() for r in c.execute("SELECT username FROM users").fetchall()
        }
        linked_master_ids = {
            r[0] for r in c.execute("SELECT master_id FROM users WHERE master_id IS NOT NULL").fetchall()
        }
        for mr in master_rows:
            if mr["id"] not in linked_master_ids:
                by_name = c.execute(
                    "SELECT id FROM users WHERE display_name = ?", (mr["name"],)
                ).fetchone()
                if not by_name:
                    uname = _slugify_username(mr["name"], existing_usernames)
                    existing_usernames.add(uname)
                    c.execute(
                        "INSERT INTO users (username, role, display_name, avatar, pin_hash, pin_salt, master_id, active, created_at) "
                        "VALUES (?, 'mechanic', ?, ?, '', '', ?, 1, ?)",
                        (uname, mr["name"], _make_avatar(mr["name"]), mr["id"], now_iso),
                    )

        conn.commit()
    _db_initialized = True
    if is_db_in_onedrive():
        get_logger("db").warning("SQLite database is located inside OneDrive folder: %s", DB_PATH)


# ---------------- App Settings ----------------

def get_app_settings(mask_secrets: bool = False) -> dict:
    init_db()
    with _get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    raw = {r["key"]: r["value"] for r in rows}
    out: dict = {}
    for k, default in DEFAULT_APP_SETTINGS.items():
        if k not in raw:
            out[k] = default
        elif isinstance(default, bool):
            out[k] = str(raw[k]).lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int):
            try:
                out[k] = int(round(float(raw[k])))
            except Exception:
                out[k] = default
        else:
            out[k] = str(raw[k])
    if mask_secrets:
        out["has_smtp_password"] = bool(out.get("smtp_password"))
        out["smtp_password"] = ""
    return out


def update_app_settings(updates: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    clean: dict[str, str] = {}
    changed_keys: list[str] = []
    for k, v in (updates or {}).items():
        if k not in DEFAULT_APP_SETTINGS or v is None:
            continue
        default = DEFAULT_APP_SETTINGS[k]
        if k == "smtp_password":
            pw_val = str(v)
            if not pw_val:
                continue
            clean[k] = pw_val
        elif k == "smtp_port":
            val = max(1, min(65535, int(v)))
            clean[k] = str(val)
        elif k == "session_timeout_hours":
            val = max(1, min(720, int(v)))
            clean[k] = str(val)
        elif k == "default_page_size":
            val = int(v)
            if val not in (10, 20, 50):
                raise ValueError("Размер страницы должен быть 10, 20 или 50")
            clean[k] = str(val)
        elif k == "auto_backup_keep":
            val = max(1, min(50, int(v)))
            clean[k] = str(val)
        elif k == "hourly_rate":
            val = max(0, int(v))
            clean[k] = str(val)
        elif k == "default_warranty_days":
            val = max(0, min(3650, int(v)))
            clean[k] = str(val)
        elif isinstance(default, bool):
            clean[k] = "1" if bool(v) else "0"
        else:
            clean[k] = str(v).strip()[:1000]
        changed_keys.append(k)

    if clean:
        with _get_conn() as conn:
            for k, val_str in clean.items():
                conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, val_str),
                )
            conn.commit()
        ar = str(actor.get("role", "admin")) if actor else "system"
        an = str(actor.get("display_name", "Система")) if actor else "Система"
        log_audit(ar, an, "settings_update", "settings", "app", {"keys": changed_keys})
    return get_app_settings(mask_secrets=True)


# ---------------- Auth, Users & Sessions ----------------

def _serialize_user(row: sqlite3.Row, public: bool = False) -> dict:
    has_pw = bool(row["pin_hash"])
    keys = row.keys()
    if public:
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "display_name": row["display_name"],
            "avatar": row["avatar"],
            "has_password": has_pw,
            "specialty": row["specialty"] if "specialty" in keys and row["specialty"] else "",
        }
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "display_name": row["display_name"],
        "avatar": row["avatar"],
        "email": row["email"] if "email" in keys and row["email"] else "",
        "master_id": row["master_id"],
        "specialty": row["specialty"] if "specialty" in keys and row["specialty"] else "",
        "phone": row["phone"] if "phone" in keys and row["phone"] else "",
        "active": bool(row["active"]),
        "has_password": has_pw,
        "created_at": row["created_at"] or "",
    }


def list_public_login_users() -> list[dict]:
    init_db()
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT u.id, u.username, u.role, u.display_name, u.avatar, u.pin_hash, "
            "m.specialty "
            "FROM users u LEFT JOIN masters m ON m.id = u.master_id "
            "WHERE u.active = 1 "
            "ORDER BY CASE u.role WHEN 'reception' THEN 0 WHEN 'mechanic' THEN 1 WHEN 'admin' THEN 2 ELSE 3 END, u.id ASC"
        ).fetchall()
    return [_serialize_user(r, public=True) for r in rows]


def list_users(include_inactive: bool = True) -> list[dict]:
    init_db()
    where = "" if include_inactive else "WHERE u.active = 1"
    with _get_conn() as conn:
        rows = conn.execute(
            f"SELECT u.*, m.specialty, m.phone "
            f"FROM users u LEFT JOIN masters m ON m.id = u.master_id "
            f"{where} ORDER BY u.active DESC, u.id ASC"
        ).fetchall()
    return [_serialize_user(r, public=False) for r in rows]


def _create_session_for_user(conn: sqlite3.Connection, user: sqlite3.Row) -> dict:
    token = secrets.token_urlsafe(32)
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute(
        "INSERT INTO sessions (token, role, display_name, created_at, user_id) VALUES (?, ?, ?, ?, ?)",
        (token, user["role"], user["display_name"], now_iso, user["id"]),
    )
    conn.commit()
    keys = user.keys()
    return {
        "token": token,
        "user_id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "display_name": user["display_name"],
        "avatar": user["avatar"],
        "email": user["email"] if "email" in keys and user["email"] else "",
        "master_id": user["master_id"],
        "has_password": bool(user["pin_hash"]),
        "perms": sorted(ROLE_PERMS.get(user["role"], set())),
    }


def authenticate_user(username: str, password: str = "") -> dict:
    init_db()
    ident = (username or "").strip().lower()
    if not ident:
        raise ValueError("Введите логин или email пользователя")
    with _get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = ? OR (email != '' AND LOWER(email) = ?)",
            (ident, ident),
        ).fetchone()
        if not user:
            raise PermissionError("Неверный логин/email или пароль")
        if not user["active"]:
            raise PermissionError("Учётная запись отключена администратором")
        if user["pin_hash"]:
            if not _verify_pin(password or "", user["pin_hash"], user["pin_salt"]):
                raise PermissionError("Неверный логин/email или пароль")
        sess = _create_session_for_user(conn, user)
    log_audit(user["role"], user["display_name"], "auth_login", "user", user["username"], {})
    return sess


def authenticate_role(role: str, pin: str = "") -> dict:
    init_db()
    if role not in ROLE_PERMS:
        raise ValueError("Неизвестная роль")
    with _get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE role = ? AND active = 1 ORDER BY id ASC LIMIT 1",
            (role,),
        ).fetchone()
        if not user:
            raise ValueError("Пользователь роли не найден")
        if user["pin_hash"]:
            if not _verify_pin(pin or "", user["pin_hash"], user["pin_salt"]):
                raise PermissionError("Неверный PIN-код администратора")
        sess = _create_session_for_user(conn, user)
    log_audit(user["role"], user["display_name"], "auth_switch", "session", user["role"], {})
    return sess


def get_session(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    init_db()
    timeout_hours = int(get_app_settings().get("session_timeout_hours", 24) or 24)
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT s.token, s.created_at, u.id AS user_id, u.username, u.role, "
            "u.display_name, u.avatar, u.email, u.master_id, u.pin_hash, u.active, "
            "m.specialty, m.phone "
            "FROM sessions s JOIN users u ON u.id = s.user_id "
            "LEFT JOIN masters m ON m.id = u.master_id "
            "WHERE s.token = ?",
            (token,),
        ).fetchone()
        if not row:
            # Backward-compatible fallback for legacy sessions without user_id
            row = conn.execute(
                "SELECT s.token, s.created_at, u.id AS user_id, u.username, u.role, "
                "u.display_name, u.avatar, u.email, u.master_id, u.pin_hash, u.active, "
                "m.specialty, m.phone "
                "FROM sessions s JOIN users u ON u.role = s.role "
                "LEFT JOIN masters m ON m.id = u.master_id "
                "WHERE s.token = ? AND s.user_id IS NULL ORDER BY u.id ASC LIMIT 1",
                (token,),
            ).fetchone()
        if not row or not row["active"]:
            return None
        try:
            created_dt = datetime.strptime(row["created_at"], "%Y-%m-%dT%H:%M:%S")
            age_hours = (datetime.now() - created_dt).total_seconds() / 3600.0
            if age_hours > timeout_hours:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
        except Exception:
            pass
    return {
        "token": row["token"],
        "user_id": row["user_id"],
        "username": row["username"],
        "role": row["role"],
        "display_name": row["display_name"],
        "avatar": row["avatar"],
        "email": row["email"] or "",
        "specialty": row["specialty"] or "",
        "phone": row["phone"] or "",
        "master_id": row["master_id"],
        "has_password": bool(row["pin_hash"]),
        "perms": sorted(ROLE_PERMS.get(row["role"], set())),
    }


def logout_session(token: Optional[str]) -> bool:
    if not token:
        return False
    init_db()
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return cur.rowcount > 0


def revoke_all_sessions(except_token: Optional[str] = None, actor: Optional[dict] = None) -> int:
    init_db()
    with _get_conn() as conn:
        if except_token:
            cur = conn.execute("DELETE FROM sessions WHERE token != ?", (except_token,))
        else:
            cur = conn.execute("DELETE FROM sessions")
        conn.commit()
        count = cur.rowcount
    ar = str(actor.get("role", "admin")) if actor else "system"
    an = str(actor.get("display_name", "Система")) if actor else "Система"
    log_audit(ar, an, "sessions_revoke_all", "session", "all", {"revoked": count})
    return count


def create_user_account(data: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    display_name = str(data.get("display_name") or "").strip()
    if len(display_name) < 2:
        raise ValueError("ФИО должно содержать минимум 2 символа")
    role = str(data.get("role") or "mechanic").strip()
    if role not in ROLE_PERMS:
        raise ValueError("Неизвестная роль пользователя")
    password = str(data.get("password") or "").strip()
    if password and len(password) < 4:
        raise ValueError("Пароль должен содержать минимум 4 символа")
    raw_email = str(data.get("email") or "").strip()
    email = validate_email_address(raw_email) if raw_email else ""
    specialty = str(data.get("specialty") or ("Руководитель" if role == "admin" else "Механик")).strip()
    phone = str(data.get("phone") or "").strip()
    is_master = data.get("is_master")
    if is_master is None:
        is_master = role in ("mechanic", "reception")
    is_master = bool(is_master)

    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    pin_hash, pin_salt = _hash_pin(password) if password else ("", "")

    with _get_conn() as conn:
        if email:
            dup_em = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
            if dup_em:
                raise ValueError("Пользователь с такой электронной почтой уже зарегистрирован")
        existing_un = {r[0].lower() for r in conn.execute("SELECT username FROM users").fetchall()}
        raw_un = str(data.get("username") or "").strip().lower()
        if raw_un:
            if not re.fullmatch(r"[a-z0-9_.-]{3,32}", raw_un):
                raise ValueError("Логин должен содержать 3–32 символа: латиница, цифры, _, ., -")
            if raw_un in existing_un:
                raise ValueError(f"Логин '{raw_un}' уже занят")
            username = raw_un
        else:
            username = _slugify_username(display_name, existing_un)

        master_id = None
        if is_master:
            m_row = conn.execute("SELECT id FROM masters WHERE name = ?", (display_name,)).fetchone()
            if m_row:
                conn.execute(
                    "UPDATE masters SET specialty = ?, phone = ?, active = 1 WHERE id = ?",
                    (specialty, phone, m_row["id"]),
                )
                master_id = m_row["id"]
            else:
                m_cur = conn.execute(
                    "INSERT INTO masters (name, specialty, phone, active) VALUES (?, ?, ?, 1)",
                    (display_name, specialty, phone),
                )
                master_id = m_cur.lastrowid

        cur = conn.execute(
            "INSERT INTO users (username, role, display_name, avatar, email, pin_hash, pin_salt, master_id, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (username, role, display_name, _make_avatar(display_name), email, pin_hash, pin_salt, master_id, now_iso),
        )
        uid = cur.lastrowid
        conn.commit()
        row = conn.execute(
            "SELECT u.*, m.specialty, m.phone FROM users u LEFT JOIN masters m ON m.id = u.master_id WHERE u.id = ?",
            (uid,),
        ).fetchone()
    ar = str(actor.get("role", "admin")) if actor else "system"
    an = str(actor.get("display_name", "Система")) if actor else "Система"
    log_audit(ar, an, "user_create", "user", username, {"role": role, "is_master": is_master, "has_password": bool(password)})
    return _serialize_user(row, public=False)


def update_user_account(user_id: int, data: dict, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return None

        new_name = str(data["display_name"]).strip() if data.get("display_name") is not None else user["display_name"]
        if len(new_name) < 2:
            raise ValueError("ФИО должно содержать минимум 2 символа")
        new_role = str(data["role"]).strip() if data.get("role") is not None else user["role"]
        if new_role not in ROLE_PERMS:
            raise ValueError("Неизвестная роль пользователя")
        new_active = int(bool(data["active"])) if data.get("active") is not None else int(user["active"])
        if data.get("email") is not None:
            raw_em = str(data["email"]).strip()
            new_email = validate_email_address(raw_em) if raw_em else ""
            if new_email:
                dup = conn.execute(
                    "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                    (new_email, user_id),
                ).fetchone()
                if dup:
                    raise ValueError("Эта электронная почта уже используется другим пользователем")
        else:
            new_email = user["email"] or ""

        # Protect last active admin
        if user["role"] == "admin" and user["active"] == 1 and (new_role != "admin" or new_active == 0):
            other_admins = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?",
                (user_id,),
            ).fetchone()[0]
            if other_admins == 0:
                raise ValueError("Нельзя отключить или понизить единственного активного администратора")

        master_id = user["master_id"]
        is_master_flag = data.get("is_master")
        specialty = data.get("specialty")
        phone = data.get("phone")

        if is_master_flag is True and not master_id:
            m_row = conn.execute("SELECT id FROM masters WHERE name = ?", (new_name,)).fetchone()
            if m_row:
                master_id = m_row["id"]
                conn.execute(
                    "UPDATE masters SET specialty = ?, phone = ?, active = ? WHERE id = ?",
                    (str(specialty or "Механик").strip(), str(phone or "").strip(), new_active, master_id),
                )
            else:
                m_cur = conn.execute(
                    "INSERT INTO masters (name, specialty, phone, active) VALUES (?, ?, ?, ?)",
                    (new_name, str(specialty or "Механик").strip(), str(phone or "").strip(), new_active),
                )
                master_id = m_cur.lastrowid
        elif master_id:
            existing_m = conn.execute("SELECT * FROM masters WHERE id = ?", (master_id,)).fetchone()
            if existing_m:
                m_spec = str(specialty).strip() if specialty is not None else existing_m["specialty"]
                m_phone = str(phone).strip() if phone is not None else existing_m["phone"]
                m_active = 0 if is_master_flag is False else new_active
                conn.execute(
                    "UPDATE masters SET name = ?, specialty = ?, phone = ?, active = ? WHERE id = ?",
                    (new_name, m_spec, m_phone, m_active, master_id),
                )

        conn.execute(
            "UPDATE users SET display_name = ?, role = ?, avatar = ?, email = ?, master_id = ?, active = ? WHERE id = ?",
            (new_name, new_role, _make_avatar(new_name), new_email, master_id, new_active, user_id),
        )
        if new_active == 0:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.commit()

        row = conn.execute(
            "SELECT u.*, m.specialty, m.phone FROM users u LEFT JOIN masters m ON m.id = u.master_id WHERE u.id = ?",
            (user_id,),
        ).fetchone()

    ar = str(actor.get("role", "admin")) if actor else "system"
    an = str(actor.get("display_name", "Система")) if actor else "Система"
    log_audit(ar, an, "user_update", "user", row["username"], {"role": new_role, "active": bool(new_active)})
    return _serialize_user(row, public=False)


def set_user_password(
    user_id: int,
    new_password: str,
    actor: Optional[dict] = None,
    except_token: Optional[str] = None,
) -> bool:
    init_db()
    clean_new = (new_password or "").strip()
    if len(clean_new) < 4:
        raise ValueError("Пароль должен содержать минимум 4 символа")
    with _get_conn() as conn:
        user = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return False
        new_hash, new_salt = _hash_pin(clean_new)
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_salt = ? WHERE id = ?",
            (new_hash, new_salt, user_id),
        )
        if except_token:
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token != ?",
                (user_id, except_token),
            )
        else:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.commit()
    ar = str(actor.get("role", "admin")) if actor else "system"
    an = str(actor.get("display_name", "Система")) if actor else "Система"
    log_audit(ar, an, "user_password_set", "user", user["username"], {})
    return True


def change_own_password(user_id: int, old_password: str, new_password: str) -> bool:
    init_db()
    clean_new = (new_password or "").strip()
    if len(clean_new) < 4:
        raise ValueError("Новый пароль должен содержать минимум 4 символа")
    with _get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return False
        if user["pin_hash"] and not _verify_pin(old_password or "", user["pin_hash"], user["pin_salt"]):
            return False
        new_hash, new_salt = _hash_pin(clean_new)
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_salt = ? WHERE id = ?",
            (new_hash, new_salt, user_id),
        )
        conn.commit()
    log_audit(user["role"], user["display_name"], "password_change_self", "user", user["username"], {})
    return True


def change_admin_pin(old_pin: str, new_pin: str) -> bool:
    init_db()
    clean_new = (new_pin or "").strip()
    if len(clean_new) < 4:
        raise ValueError("Новый PIN должен содержать минимум 4 символа")
    with _get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE role = 'admin' AND active = 1 ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if not user or not _verify_pin(old_pin or "", user["pin_hash"], user["pin_salt"]):
            return False
        new_hash, new_salt = _hash_pin(clean_new)
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_salt = ? WHERE id = ?",
            (new_hash, new_salt, user["id"]),
        )
        conn.commit()
    log_audit("admin", user["display_name"], "pin_change", "user", user["username"], {})
    return True


def register_user_account(data: dict) -> dict:
    init_db()
    display_name = str(data.get("display_name") or "").strip()
    if len(display_name) < 2:
        raise ValueError("ФИО должно содержать минимум 2 символа")
    email = validate_email_address(data.get("email") or "")
    password = str(data.get("password") or "")
    confirm_password = str(data.get("confirm_password") or "")
    if len(password.strip()) < 4:
        raise ValueError("Пароль должен содержать минимум 4 символа")
    if password != confirm_password:
        raise ValueError("Пароль и подтверждение пароля не совпадают")

    created = create_user_account(
        {
            "display_name": display_name,
            "username": str(data.get("username") or "").strip(),
            "email": email,
            "role": "mechanic",
            "password": password.strip(),
            "specialty": str(data.get("specialty") or "Механик").strip(),
            "phone": str(data.get("phone") or "").strip(),
            "is_master": True,
        },
        actor={"role": "self", "display_name": display_name},
    )
    with _get_conn() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (created["id"],)).fetchone()
        sess = _create_session_for_user(conn, user_row)
    log_audit("mechanic", display_name, "user_register", "user", created["username"], {"email": email})
    return sess


def update_own_profile(user_id: int, data: dict) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return None
        new_name = str(data["display_name"]).strip() if data.get("display_name") is not None else user["display_name"]
        if len(new_name) < 2:
            raise ValueError("ФИО должно содержать минимум 2 символа")
        if data.get("email") is not None:
            raw_em = str(data["email"]).strip()
            new_email = validate_email_address(raw_em) if raw_em else ""
            if new_email:
                dup = conn.execute(
                    "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                    (new_email, user_id),
                ).fetchone()
                if dup:
                    raise ValueError("Эта электронная почта уже используется другим пользователем")
        else:
            new_email = user["email"] or ""

        if user["master_id"]:
            m_row = conn.execute("SELECT * FROM masters WHERE id = ?", (user["master_id"],)).fetchone()
            if m_row:
                m_spec = str(data["specialty"]).strip() if data.get("specialty") is not None else m_row["specialty"]
                m_phone = str(data["phone"]).strip() if data.get("phone") is not None else m_row["phone"]
                conn.execute(
                    "UPDATE masters SET name = ?, specialty = ?, phone = ? WHERE id = ?",
                    (new_name, m_spec, m_phone, user["master_id"]),
                )

        conn.execute(
            "UPDATE users SET display_name = ?, avatar = ?, email = ? WHERE id = ?",
            (new_name, _make_avatar(new_name), new_email, user_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT u.*, m.specialty, m.phone FROM users u LEFT JOIN masters m ON m.id = u.master_id WHERE u.id = ?",
            (user_id,),
        ).fetchone()
    log_audit(row["role"], row["display_name"], "profile_update", "user", row["username"], {"email": new_email})
    return _serialize_user(row, public=False)


def create_password_reset_code(email: str) -> dict:
    init_db()
    clean_email = validate_email_address(email)
    now = datetime.now()
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%S")
    expires_iso = (now + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%S")
    code = f"{secrets.randbelow(900000) + 100000}"
    code_hash, code_salt = _hash_pin(code)

    with _get_conn() as conn:
        user = conn.execute(
            "SELECT id, username, display_name, email, active FROM users WHERE LOWER(email) = ?",
            (clean_email,),
        ).fetchone()
        if not user or not user["active"]:
            raise ValueError("Активный пользователь с такой электронной почтой не найден")
        conn.execute(
            "UPDATE password_reset_codes SET used = 1 WHERE user_id = ? AND used = 0",
            (user["id"],),
        )
        conn.execute(
            "INSERT INTO password_reset_codes (user_id, email, code_hash, code_salt, expires_at, used, created_at) "
            "VALUES (?, ?, ?, ?, ?, 0, ?)",
            (user["id"], clean_email, code_hash, code_salt, expires_iso, now_iso),
        )
        conn.commit()
    log_audit("system", user["display_name"], "password_reset_request", "user", user["username"], {"email": clean_email})
    return {
        "user_id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "email": clean_email,
        "code": code,
        "expires_at": expires_iso,
    }


def confirm_password_reset(email: str, code: str, new_password: str, confirm_password: str) -> bool:
    init_db()
    clean_email = validate_email_address(email)
    clean_code = str(code or "").strip()
    clean_new = str(new_password or "").strip()
    if len(clean_new) < 4:
        raise ValueError("Новый пароль должен содержать минимум 4 символа")
    if new_password != confirm_password:
        raise ValueError("Новый пароль и подтверждение не совпадают")
    if not clean_code:
        return False

    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM password_reset_codes WHERE LOWER(email) = ? AND used = 0 ORDER BY id DESC LIMIT 1",
            (clean_email,),
        ).fetchone()
        if not row:
            return False
        if row["expires_at"] < now_iso:
            conn.execute("UPDATE password_reset_codes SET used = 1 WHERE id = ?", (row["id"],))
            conn.commit()
            return False
        if not _verify_pin(clean_code, row["code_hash"], row["code_salt"]):
            return False
        new_hash, new_salt = _hash_pin(clean_new)
        conn.execute(
            "UPDATE users SET pin_hash = ?, pin_salt = ? WHERE id = ?",
            (new_hash, new_salt, row["user_id"]),
        )
        conn.execute("UPDATE password_reset_codes SET used = 1 WHERE user_id = ?", (row["user_id"],))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))
        user = conn.execute("SELECT username, role, display_name FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        conn.commit()
    if user:
        log_audit(user["role"], user["display_name"], "password_reset_confirm", "user", user["username"], {})
    return True


# ---------------- Audit Log ----------------

def log_audit(
    actor_role: str,
    actor_name: str,
    action: str,
    entity_type: str,
    entity_id,
    details: Optional[dict] = None,
) -> None:
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT INTO audit_log (created_at, actor_role, actor_name, action, entity_type, entity_id, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    str(actor_role or "system"),
                    str(actor_name or "Система"),
                    str(action),
                    str(entity_type),
                    str(entity_id),
                    json.dumps(details or {}, ensure_ascii=False),
                ),
            )
            conn.commit()
    except Exception as exc:
        get_logger("audit").error("Failed to write audit log: %s", exc)


def list_audit_log(limit: int = 100, q: Optional[str] = None, action: Optional[str] = None) -> list[dict]:
    init_db()
    where = []
    params: list = []
    if action and action.strip():
        where.append("action = ?")
        params.append(action.strip())
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(actor_name LIKE ? OR action LIKE ? OR entity_type LIKE ? OR entity_id LIKE ? OR details_json LIKE ?)")
        params.extend([like, like, like, like, like])
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    params.append(max(1, min(500, int(limit))))
    with _get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM audit_log{where_sql} ORDER BY id DESC LIMIT ?", params
        ).fetchall()
    out = []
    for r in rows:
        try:
            details = json.loads(r["details_json"] or "{}")
        except Exception:
            details = {}
        out.append({
            "id": r["id"],
            "created_at": r["created_at"],
            "actor_role": r["actor_role"],
            "actor_name": r["actor_name"],
            "action": r["action"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "details": details,
        })
    return out


# ---------------- Backups ----------------

def create_db_backup(keep_last: int = 10) -> dict:
    init_db()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    backup_path = BACKUP_DIR / f"autoservice_backup_{stamp}.db"
    src = sqlite3.connect(DB_PATH, timeout=5.0)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    # Prune oldest backups beyond keep_last
    files = sorted(BACKUP_DIR.glob("autoservice_backup_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep_last:]:
        try:
            old.unlink()
        except Exception:
            pass
    info = {
        "filename": backup_path.name,
        "path": str(backup_path),
        "size_bytes": backup_path.stat().st_size,
        "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    get_logger("backup").info("Created SQLite backup: %s (%d bytes)", info["filename"], info["size_bytes"])
    return info


def list_db_backups() -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    files = sorted(BACKUP_DIR.glob("autoservice_backup_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {
            "filename": p.name,
            "size_bytes": p.stat().st_size,
            "created_at": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%dT%H:%M:%S"),
        }
        for p in files
    ]


# ---------------- Live Sync Fingerprint ----------------

def get_db_fingerprint() -> dict:
    init_db()
    with _get_conn() as conn:
        o_row = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(total), 0), "
            "COALESCE(GROUP_CONCAT(id || ':' || status || ':' || COALESCE(last_eval_id, 0) || ':' || COALESCE(deleted_at, '')), '') "
            "FROM orders"
        ).fetchone()
        e_row = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM evaluations"
        ).fetchone()
        r_row = conn.execute(
            "SELECT COALESCE(GROUP_CONCAT(key || '=' || value), '') FROM rules_config"
        ).fetchone()
        s_row = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM support_messages"
        ).fetchone()
        a_row = conn.execute(
            "SELECT COALESCE(GROUP_CONCAT(key || '=' || CASE WHEN key='api_key' THEN CASE WHEN value!='' THEN 'set' ELSE 'empty' END ELSE value END), '') FROM ai_config"
        ).fetchone()
    return {
        "orders_sig": tuple(o_row),
        "evals_sig": tuple(e_row),
        "rules_sig": r_row[0],
        "support_sig": tuple(s_row),
        "ai_sig": a_row[0],
    }
