import atexit
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Always run tests against an isolated temporary SQLite database so real user data & passwords are never touched
_TEST_TMPDIR = Path(tempfile.mkdtemp(prefix="autoservice_test_"))
os.environ["AUTOSERVICE_DB_PATH"] = str(_TEST_TMPDIR / "test_autoservice.db")
os.environ["AUTOSERVICE_ADMIN_PIN"] = "1234"


def _cleanup_test_tmpdir():
    shutil.rmtree(_TEST_TMPDIR, ignore_errors=True)


atexit.register(_cleanup_test_tmpdir)

import uvicorn
import expert_engine
import main


def _req(base: str, method: str, path: str, body=None, token: str = ""):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Auth-Token"] = token
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            text = raw.decode("utf-8")
            if "application/json" in ctype:
                return resp.status, json.loads(text)
            return resp.status, text
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


class AutoServiceProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        expert_engine.init_db(force=True)
        conn = sqlite3.connect(expert_engine.DB_PATH)
        conn.execute("PRAGMA foreign_keys=ON;")
        cls.initial_eval_ids = {r[0] for r in conn.execute("SELECT id FROM evaluations").fetchall()}
        cls.initial_order_ids = {r[0] for r in conn.execute("SELECT id FROM orders").fetchall()}
        cls.initial_price_ids = {r[0] for r in conn.execute("SELECT id FROM pricelist").fetchall()}
        cls.initial_master_ids = {r[0] for r in conn.execute("SELECT id FROM masters").fetchall()}
        cls.initial_user_ids = {r[0] for r in conn.execute("SELECT id FROM users").fetchall()}
        cls.initial_audit_ids = {r[0] for r in conn.execute("SELECT id FROM audit_log").fetchall()}
        cls.initial_support_ids = {r[0] for r in conn.execute("SELECT id FROM support_messages").fetchall()}
        cls.initial_session_tokens = {r[0] for r in conn.execute("SELECT token FROM sessions").fetchall()}
        cls.initial_backups = {p.name for p in expert_engine.BACKUP_DIR.glob("*.db")} if expert_engine.BACKUP_DIR.exists() else set()
        cls.saved_order_1001 = dict(zip(
            [c[1] for c in conn.execute("PRAGMA table_info(orders)").fetchall()],
            conn.execute("SELECT * FROM orders WHERE id = 1001").fetchone(),
        ))
        cls.saved_rules_config = dict(conn.execute("SELECT key, value FROM rules_config").fetchall())
        cls.saved_app_settings = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
        conn.close()

        cls.port = 18785
        cls.base = f"http://127.0.0.1:{cls.port}"
        config = uvicorn.Config(main.app, host="127.0.0.1", port=cls.port, log_level="error")
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()

        for _ in range(50):
            try:
                st, _ = _req(cls.base, "GET", "/api/orders")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("FastAPI test server failed to start")

        # Obtain test tokens
        st, rec = _req(cls.base, "POST", "/api/auth/switch", {"role": "reception"})
        assert st == 200
        cls.rec_token = rec["token"]

        st, adm = _req(cls.base, "POST", "/api/auth/switch", {"role": "admin", "pin": "1234"})
        assert st == 200
        cls.admin_token = adm["token"]

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=3)
        conn = sqlite3.connect(expert_engine.DB_PATH)
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute(
            "UPDATE orders SET budget_level = ?, last_eval_id = ?, deleted_at = ? WHERE id = 1001",
            (cls.saved_order_1001["budget_level"], cls.saved_order_1001["last_eval_id"], cls.saved_order_1001["deleted_at"]),
        )
        for rk, rv in cls.saved_rules_config.items():
            conn.execute(
                "INSERT INTO rules_config (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (rk, rv),
            )
        conn.execute("DELETE FROM app_settings")
        for sk, sv in cls.saved_app_settings.items():
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?)",
                (sk, sv),
            )
        for table, initial_ids in (
            ("evaluations", cls.initial_eval_ids),
            ("orders", cls.initial_order_ids),
            ("pricelist", cls.initial_price_ids),
            ("users", cls.initial_user_ids),
            ("masters", cls.initial_master_ids),
            ("audit_log", cls.initial_audit_ids),
        ):
            curr = {r[0] for r in conn.execute(f"SELECT id FROM {table}").fetchall()}
            for rid in curr - initial_ids:
                conn.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))
            mx = conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
            conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (mx, table))
        curr_tokens = {r[0] for r in conn.execute("SELECT token FROM sessions").fetchall()}
        for tk in curr_tokens - cls.initial_session_tokens:
            conn.execute("DELETE FROM sessions WHERE token = ?", (tk,))
        curr_sup = {r[0] for r in conn.execute("SELECT id FROM support_messages").fetchall()}
        for sid in curr_sup - cls.initial_support_ids:
            conn.execute("DELETE FROM support_messages WHERE id = ?", (sid,))
        mx_sup = conn.execute("SELECT COALESCE(MAX(id), 0) FROM support_messages").fetchone()[0]
        conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'support_messages'", (mx_sup,))
        conn.commit()
        conn.close()
        if expert_engine.BACKUP_DIR.exists():
            for p in expert_engine.BACKUP_DIR.glob("*.db"):
                if p.name not in cls.initial_backups:
                    p.unlink()

    def test_01_modular_assets_and_no_hardcoded_pin(self):
        st, html = _req(self.base, "GET", "/")
        self.assertEqual(st, 200)
        for asset in ("/static/css/app.css", "/static/js/core.js", "/static/js/settings.js", "/static/js/crm.js", "/static/js/sppr_ai.js"):
            ast, body = _req(self.base, "GET", asset)
            self.assertEqual(ast, 200)
            self.assertGreater(len(body), 500)
            if asset.endswith(".js"):
                self.assertNotIn("'1234'", body)
                self.assertNotIn('"1234"', body)

    def test_02_real_backend_rbac(self):
        # Unauthenticated write -> 401
        st, _ = _req(self.base, "DELETE", "/api/orders/1001")
        self.assertEqual(st, 401)
        # Wrong admin PIN -> 401
        st, _ = _req(self.base, "POST", "/api/auth/switch", {"role": "admin", "pin": "0000"})
        self.assertEqual(st, 401)
        # Reception denied on admin-only endpoints -> 403
        for method, path, body in (
            ("DELETE", "/api/orders/1001", None),
            ("PUT", "/api/expert/rules-config", {"rule1_mileage": 100000}),
            ("POST", "/api/pricelist", {"category": "ТО", "name": "X"}),
            ("GET", "/api/audit", None),
            ("POST", "/api/backups", None),
        ):
            st, _ = _req(self.base, method, path, body, token=self.rec_token)
            self.assertEqual(st, 403, f"Expected 403 for {method} {path}, got {st}")

    def test_03_orders_items_validation_pagination_soft_delete_audit(self):
        # Invalid phone & VIN rejected
        bad = {
            "client": "Тест", "phone": "123", "car": "Car", "plate": "001 TST",
            "vin": "123", "mileage": 1000, "master": "Дмитрий Волков",
            "budget_level": "B · Проверенные аналоги", "work_description": "ТО",
        }
        st, _ = _req(self.base, "POST", "/api/orders", bad, token=self.rec_token)
        self.assertEqual(st, 422)

        # Create multi-line order with discount, payment, deadline
        good = {
            **bad,
            "phone": "+7 701 555-66-77",
            "vin": "JTMBF3HK183219999",
            "deadline": "1-2 д",
            "discount_pct": 10.0,
            "payment_method": "Kaspi / Карта",
            "items": [
                {"item_type": "work", "description": "Работа 1", "qty": 2, "unit_price": 10000},
                {"item_type": "part", "description": "Фильтр", "qty": 1, "unit_price": 10000},
            ],
        }
        st, created = _req(self.base, "POST", "/api/orders", good, token=self.rec_token)
        self.assertEqual(st, 201)
        oid = created["id"]
        self.assertEqual(created["total"], 27000)  # (20000 + 10000) * 0.9
        self.assertEqual(len(created["items"]), 2)
        self.assertEqual(created["deadline"], "1-2 д")

        # Server-side pagination
        st, pg = _req(self.base, "GET", "/api/orders?page=1&page_size=2")
        self.assertEqual(st, 200)
        self.assertEqual(len(pg["items"]), 2)
        self.assertGreaterEqual(pg["total"], 5)

        # Vehicle lookup
        st, hits = _req(self.base, "GET", "/api/vehicles/lookup?q=001+TST")
        self.assertEqual(st, 200)
        self.assertTrue(any(h["id"] == oid for h in hits))

        # Status -> Выдан и оплачен sets closed_at & paid_amount
        st, closed = _req(self.base, "PATCH", f"/api/orders/{oid}/status", {"status": "Выдан и оплачен"}, token=self.rec_token)
        self.assertEqual(st, 200)
        self.assertIsNotNone(closed["closed_at"])
        self.assertEqual(closed["paid_amount"], 27000)

        # Soft delete & restore (Admin)
        st, _ = _req(self.base, "DELETE", f"/api/orders/{oid}", token=self.admin_token)
        self.assertEqual(st, 200)
        st, active_list = _req(self.base, "GET", "/api/orders")
        self.assertFalse(any(o["id"] == oid for o in active_list))
        st, restored = _req(self.base, "POST", f"/api/orders/{oid}/restore", token=self.admin_token)
        self.assertEqual(st, 200)
        self.assertIsNone(restored["deleted_at"])

        # Audit log recorded actions
        st, audit = _req(self.base, "GET", "/api/audit?limit=20", token=self.admin_token)
        self.assertEqual(st, 200)
        actions = {a["action"] for a in audit}
        self.assertIn("order_soft_delete", actions)
        self.assertIn("order_restore", actions)

    def test_04_masters_pricelist_edit_backups_analytics(self):
        st, m = _req(self.base, "POST", "/api/masters", {"name": "Иван Петров", "specialty": "Электрик"}, token=self.admin_token)
        self.assertEqual(st, 201)
        st, _ = _req(self.base, "DELETE", f"/api/masters/{m['id']}", token=self.admin_token)
        self.assertEqual(st, 200)

        st, pl = _req(self.base, "POST", "/api/pricelist", {
            "category": "Плановое ТО", "name": "Тестовая услуга", "work_cost": 5000,
            "stock_a": 0, "stock_b": 4, "stock_c": 8,
        }, token=self.admin_token)
        self.assertEqual(st, 201)
        st, pl_upd = _req(self.base, "PUT", f"/api/pricelist/{pl['id']}", {"work_cost": 7500, "stock_a": 3}, token=self.admin_token)
        self.assertEqual(st, 200)
        self.assertEqual(pl_upd["work_cost"], 7500)
        self.assertEqual(pl_upd["stock_a"], 3)
        st, _ = _req(self.base, "DELETE", f"/api/pricelist/{pl['id']}", token=self.admin_token)
        self.assertEqual(st, 200)

        # Period analytics
        st, an_all = _req(self.base, "GET", "/api/analytics?period=all")
        self.assertEqual(st, 200)
        self.assertIn("db_info", an_all)
        st, an_today = _req(self.base, "GET", "/api/analytics?period=today")
        self.assertEqual(st, 200)
        self.assertEqual(an_today["period"], "today")

        # SQLite Backup
        st, bkp = _req(self.base, "POST", "/api/backups", token=self.admin_token)
        self.assertEqual(st, 201)
        self.assertGreater(bkp["size_bytes"], 1024)

    def test_05_csv_escape_pii_anonymization_and_chat_scopes(self):
        # CSV formula injection neutralization
        self.assertEqual(main._csv_safe("=CMD()"), "'=CMD()")
        self.assertEqual(main._csv_safe("+123"), "'+123")

        # Gemini prompt must NOT leak phone, VIN, plate, surname, or PIN
        prompt = expert_engine._build_live_sto_context("reception", "test", "Расскажи про #1001") if hasattr(expert_engine, "_build_live_sto_context") else ""
        from services.ai_support import _build_live_sto_context
        prompt = _build_live_sto_context("reception", "test", "Расскажи про #1001")
        self.assertNotIn("+7 701 234-56-78", prompt)
        self.assertNotIn("JTMBF3HK183218746", prompt)
        self.assertNotIn("247 KOA 02", prompt)
        self.assertNotIn("Коваленко", prompt)
        self.assertNotIn("1234", prompt)
        self.assertIn("#1001", prompt)

        # Per-role support chat isolation
        _, adm_before = _req(self.base, "GET", "/api/support/messages", token=self.admin_token)
        _, rec_before = _req(self.base, "GET", "/api/support/messages", token=self.rec_token)
        mock_resp = {"candidates": [{"content": {"parts": [{"text": "Ответ для роли."}]}}]}
        with patch("services.ai_support._http_post_gemini", return_value=mock_resp):
            _req(self.base, "POST", "/api/support/chat", {"message": "Секрет админа"}, token=self.admin_token)
            st, adm_msgs = _req(self.base, "GET", "/api/support/messages", token=self.admin_token)
            st, rec_msgs = _req(self.base, "GET", "/api/support/messages", token=self.rec_token)
            self.assertEqual(len(adm_msgs), len(adm_before) + 2)
            self.assertEqual(len(rec_msgs), len(rec_before))

    def test_06_sppr_ahp_and_rule2_stock_and_pyside6(self):
        st, ahp = _req(self.base, "POST", "/api/expert/ahp", {
            "pairwise": {
                "cost_reliability": 1, "cost_speed": 2, "cost_compatibility": 2,
                "reliability_speed": 2, "reliability_compatibility": 2, "speed_compatibility": 1,
            }
        })
        self.assertEqual(st, 200)
        self.assertTrue(ahp["is_consistent"])
        self.assertEqual(sum(ahp["weights_pct"].values()), 100)

        # Rule 2 triggers on real warehouse OEM shortage even at normal urgency
        _, pl_list = _req(self.base, "GET", "/api/pricelist")
        sample = pl_list[0]
        orig_stock_a = sample.get("stock_a", 2)
        try:
            _req(self.base, "PUT", f"/api/pricelist/{sample['id']}", {"stock_a": 0, "stock_b": 4}, token=self.admin_token)
            a_rules = expert_engine.apply_expert_rules("A", {"A": 8.5, "B": 7.0, "C": 5.0}, {"mileage": 50000, "work_cost": 10000, "urgency": "normal"})
            self.assertTrue(any("ПРАВИЛО 2" in r["rule"] for r in a_rules))
        finally:
            _req(self.base, "PUT", f"/api/pricelist/{sample['id']}", {"stock_a": orig_stock_a}, token=self.admin_token)

        # PySide6 & app.py smoke test
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        import expert_pyside6
        import app as desktop_app
        qa = expert_pyside6.QApplication.instance() or expert_pyside6.QApplication([])
        w = expert_pyside6.ExpertSystemWindow()
        self.assertEqual(w.stack.count(), 5)
        self.assertGreater(desktop_app.find_free_port(), 0)
        w.close()
        qa.processEvents()

    def test_07_settings_and_per_master_auth(self):
        # Non-admin denied on user & settings endpoints
        for method, path, body in (
            ("GET", "/api/users", None),
            ("POST", "/api/users", {"display_name": "Nope", "role": "mechanic"}),
            ("PUT", "/api/settings", {"company_name": "Hack"}),
            ("PUT", "/api/users/1/password", {"new_password": "hacked"}),
        ):
            st, _ = _req(self.base, method, path, body, token=self.rec_token)
            self.assertEqual(st, 403, f"Expected 403 for {method} {path}, got {st}")

        # Admin creates a new master with individual login & password
        st, created_user = _req(self.base, "POST", "/api/users", {
            "display_name": "Тест Мастеров",
            "username": "test_master_qa",
            "role": "mechanic",
            "password": "secret1",
            "specialty": "Электрик",
            "phone": "+7 701 999-88-77",
            "is_master": True,
        }, token=self.admin_token)
        self.assertEqual(st, 201)
        uid = created_user["id"]
        self.assertTrue(created_user["has_password"])
        self.assertIsNotNone(created_user["master_id"])

        # Appears in active masters list and public login users without leaking hash/phone
        st, masters = _req(self.base, "GET", "/api/masters")
        self.assertEqual(st, 200)
        self.assertTrue(any(m["name"] == "Тест Мастеров" for m in masters))

        st, pub = _req(self.base, "GET", "/api/auth/users")
        self.assertEqual(st, 200)
        pub_u = next(u for u in pub["users"] if u["username"] == "test_master_qa")
        self.assertTrue(pub_u["has_password"])
        self.assertNotIn("pin_hash", pub_u)
        self.assertNotIn("pin_salt", pub_u)
        self.assertNotIn("phone", pub_u)

        # Wrong password rejected, correct password accepted
        st, _ = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "wrong"})
        self.assertEqual(st, 401)
        st, login_m = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "secret1"})
        self.assertEqual(st, 200)
        self.assertEqual(login_m["display_name"], "Тест Мастеров")
        self.assertEqual(login_m["role"], "mechanic")
        m_token = login_m["token"]

        # Master can NOT delete orders or change settings
        st, _ = _req(self.base, "DELETE", "/api/orders/1001", token=m_token)
        self.assertEqual(st, 403)
        st, _ = _req(self.base, "PUT", "/api/settings", {"company_name": "Bad"}, token=m_token)
        self.assertEqual(st, 403)

        # Master changes own password
        st, _ = _req(self.base, "PUT", "/api/auth/password", {"old_password": "secret1", "new_password": "secret2"}, token=m_token)
        self.assertEqual(st, 200)
        st, _ = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "secret1"})
        self.assertEqual(st, 401)
        st, login_m2 = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "secret2"})
        self.assertEqual(st, 200)
        m2_token = login_m2["token"]

        # Admin resets master's password & revokes old sessions
        st, _ = _req(self.base, "PUT", f"/api/users/{uid}/password", {"new_password": "adminset9"}, token=self.admin_token)
        self.assertEqual(st, 200)
        st, me_revoked = _req(self.base, "GET", "/api/auth/me", token=m2_token)
        self.assertEqual(st, 200)
        self.assertFalse(me_revoked["authenticated"])
        st, login_m3 = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "adminset9"})
        self.assertEqual(st, 200)
        m3_token = login_m3["token"]

        # Admin deactivates master -> login blocked & removed from active masters
        st, _ = _req(self.base, "PUT", f"/api/users/{uid}", {"active": False}, token=self.admin_token)
        self.assertEqual(st, 200)
        st, _ = _req(self.base, "POST", "/api/auth/login", {"username": "test_master_qa", "password": "adminset9"})
        self.assertEqual(st, 401)
        st, masters_after = _req(self.base, "GET", "/api/masters")
        self.assertFalse(any(m["name"] == "Тест Мастеров" for m in masters_after))

        # Cannot deactivate the last active admin
        st, all_users = _req(self.base, "GET", "/api/users", token=self.admin_token)
        admin_u = next(u for u in all_users if u["role"] == "admin" and u["active"])
        st, _ = _req(self.base, "PUT", f"/api/users/{admin_u['id']}", {"active": False}, token=self.admin_token)
        self.assertEqual(st, 422)

        # App settings update & persistence
        st, upd_s = _req(self.base, "PUT", "/api/settings", {
            "company_name": "AutoService Pro Test",
            "require_login": True,
            "default_page_size": 20,
            "hourly_rate": 15000,
        }, token=self.admin_token)
        self.assertEqual(st, 200)
        self.assertEqual(upd_s["company_name"], "AutoService Pro Test")
        self.assertTrue(upd_s["require_login"])
        self.assertEqual(upd_s["default_page_size"], 20)
        self.assertEqual(upd_s["hourly_rate"], 15000)

        # Logout clears session
        st, _ = _req(self.base, "POST", "/api/auth/logout", token=m3_token)
        self.assertEqual(st, 200)
        st, me_out = _req(self.base, "GET", "/api/auth/me", token=m3_token)
        self.assertFalse(me_out["authenticated"])

    def test_08_registration_profile_recovery_and_email(self):
        # Mismatch password & invalid email rejected
        st, _ = _req(self.base, "POST", "/api/auth/register", {
            "display_name": "Новый Мастер", "email": "bad-email",
            "password": "pass1", "confirm_password": "pass1",
        })
        self.assertEqual(st, 422)
        st, _ = _req(self.base, "POST", "/api/auth/register", {
            "display_name": "Новый Мастер", "email": "new.master@autoservice.kz",
            "password": "pass1", "confirm_password": "pass2",
        })
        self.assertEqual(st, 422)

        # Valid registration
        st, reg = _req(self.base, "POST", "/api/auth/register", {
            "display_name": "Сергей Новиков", "email": "s.novikov@autoservice.kz",
            "password": "pass1", "confirm_password": "pass1", "specialty": "Диагност",
        })
        self.assertEqual(st, 201)
        reg_token = reg["token"]
        self.assertEqual(reg["email"], "s.novikov@autoservice.kz")

        # Duplicate email rejected
        st, _ = _req(self.base, "POST", "/api/auth/register", {
            "display_name": "Клон", "email": "s.novikov@autoservice.kz",
            "password": "pass1", "confirm_password": "pass1",
        })
        self.assertEqual(st, 422)

        # Login by email
        st, em_login = _req(self.base, "POST", "/api/auth/login", {
            "username": "s.novikov@autoservice.kz", "password": "pass1",
        })
        self.assertEqual(st, 200)
        self.assertEqual(em_login["display_name"], "Сергей Новиков")

        # Update own profile & verify persistence in /api/auth/me
        st, upd_p = _req(self.base, "PUT", "/api/auth/profile", {
            "display_name": "Сергей А. Новиков",
            "phone": "+7 702 555-11-22",
            "specialty": "Старший диагност",
        }, token=reg_token)
        self.assertEqual(st, 200)
        self.assertEqual(upd_p["display_name"], "Сергей А. Новиков")
        st, me = _req(self.base, "GET", "/api/auth/me", token=reg_token)
        self.assertEqual(me["phone"], "+7 702 555-11-22")

        # Forgot password -> recovery code -> reset password
        st, fp = _req(self.base, "POST", "/api/auth/forgot-password", {"email": "s.novikov@autoservice.kz"})
        self.assertEqual(st, 200)
        self.assertIn("demo_code", fp)
        code = fp["demo_code"]
        self.assertEqual(len(code), 6)

        st, _ = _req(self.base, "POST", "/api/auth/reset-password", {
            "email": "s.novikov@autoservice.kz", "code": "000000",
            "new_password": "pass2", "confirm_password": "pass2",
        })
        self.assertEqual(st, 401)
        st, _ = _req(self.base, "POST", "/api/auth/reset-password", {
            "email": "s.novikov@autoservice.kz", "code": code,
            "new_password": "pass2", "confirm_password": "pass2",
        })
        self.assertEqual(st, 200)
        # Old password rejected, new accepted, code cannot be reused
        st, _ = _req(self.base, "POST", "/api/auth/login", {"username": "s.novikov@autoservice.kz", "password": "pass1"})
        self.assertEqual(st, 401)
        st, _ = _req(self.base, "POST", "/api/auth/login", {"username": "s.novikov@autoservice.kz", "password": "pass2"})
        self.assertEqual(st, 200)
        st, _ = _req(self.base, "POST", "/api/auth/reset-password", {
            "email": "s.novikov@autoservice.kz", "code": code,
            "new_password": "pass3", "confirm_password": "pass3",
        })
        self.assertEqual(st, 401)

        # Email reports (invalid rejected; order, analytics, evaluation succeed & appear in outbox)
        st, _ = _req(self.base, "POST", "/api/email/send-report", {
            "recipient": "bad", "report_type": "order", "entity_id": 1001,
        }, token=self.admin_token)
        self.assertEqual(st, 422)
        st, _ = _req(self.base, "POST", "/api/email/send-report", {
            "recipient": "client@example.com", "report_type": "order", "entity_id": 1001, "note": "Готово",
        }, token=self.admin_token)
        self.assertEqual(st, 200)
        st, _ = _req(self.base, "POST", "/api/email/send-report", {
            "recipient": "boss@example.com", "report_type": "analytics",
        }, token=self.admin_token)
        self.assertEqual(st, 200)
        st, outbox = _req(self.base, "GET", "/api/email/outbox", token=self.admin_token)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(outbox), 2)

        # SMTP password masking in /api/settings
        _req(self.base, "PUT", "/api/settings", {"smtp_password": "ultra-secret-smtp"}, token=self.admin_token)
        st, cfg = _req(self.base, "GET", "/api/settings")
        self.assertEqual(st, 200)
        self.assertEqual(cfg["smtp_password"], "")
        self.assertTrue(cfg["has_smtp_password"])

        # Filtered audit log & SППР history search
        st, aud = _req(self.base, "GET", "/api/audit?action=user_register&q=novikov", token=self.admin_token)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(aud), 1)
        st, h_search = _req(self.base, "GET", "/api/expert/history?q=nonexistent_xyz_999")
        self.assertEqual(st, 200)
        self.assertEqual(len(h_search), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
