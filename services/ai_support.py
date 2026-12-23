import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional

from services.crm import get_analytics, list_orders, list_pricelist
from services.db import BASE_DIR, DEFAULT_AI_CONFIG, _get_conn, get_logger, init_db
from services.sppr import get_history, get_rules_config

GEMINI_MODELS = [
    {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite (Рекомендуется · быстрая)"},
    {"id": "gemini-3.1-flash-lite", "name": "Gemini 3.1 Flash-Lite"},
    {"id": "gemini-3.5-flash", "name": "Gemini 3.5 Flash"},
    {"id": "gemini-4-hydrogen", "name": "Gemini 4 Hydrogen"},
    {"id": "gemini-pro-latest", "name": "Gemini Pro Latest"},
]


def _fmt_num(val: int | float) -> str:
    return f"{int(round(val)):,}".replace(",", " ")


def _mask_api_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "*" * len(key)
    return f"{key[:6]}...{key[-4:]}"


def _read_dotenv_value(key: str) -> str:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return ""
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def get_ai_config(mask_key: bool = True) -> dict:
    """Single clean priority: ENV -> .env -> SQLite ai_config."""
    init_db()
    raw = {k: str(v) for k, v in DEFAULT_AI_CONFIG.items()}
    with _get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM ai_config").fetchall()
    for r in rows:
        if r["key"] in DEFAULT_AI_CONFIG:
            raw[r["key"]] = r["value"]

    os_env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    dotenv_key = _read_dotenv_value("GEMINI_API_KEY")
    db_key = raw.get("api_key", "").strip()

    if os_env_key:
        effective_key, key_source = os_env_key, "env"
    elif dotenv_key:
        effective_key, key_source = dotenv_key, "dotenv"
    elif db_key:
        effective_key, key_source = db_key, "db"
    else:
        effective_key, key_source = "", "none"

    try:
        temp = max(0.0, min(1.5, float(raw.get("temperature", DEFAULT_AI_CONFIG["temperature"]))))
    except Exception:
        temp = float(DEFAULT_AI_CONFIG["temperature"])

    env_model = os.environ.get("GEMINI_MODEL", "").strip() or _read_dotenv_value("GEMINI_MODEL")
    db_model = raw.get("model", "").strip()
    model = env_model or db_model or DEFAULT_AI_CONFIG["model"]
    if model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        model = DEFAULT_AI_CONFIG["model"]

    cfg = {
        "has_api_key": bool(effective_key),
        "api_key_masked": _mask_api_key(effective_key),
        "key_source": key_source,
        "model": model,
        "temperature": round(temp, 2),
        "system_note": raw.get("system_note", DEFAULT_AI_CONFIG["system_note"]),
        "models": GEMINI_MODELS,
    }
    if not mask_key:
        cfg["api_key"] = effective_key
    return cfg


def update_ai_config(updates: dict) -> dict:
    init_db()
    with _get_conn() as conn:
        if updates.get("clear_key"):
            conn.execute(
                "INSERT INTO ai_config (key, value) VALUES ('api_key', '') "
                "ON CONFLICT(key) DO UPDATE SET value = ''"
            )
        elif updates.get("api_key") is not None and str(updates["api_key"]).strip():
            conn.execute(
                "INSERT INTO ai_config (key, value) VALUES ('api_key', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(updates["api_key"]).strip(),),
            )
        if updates.get("model") is not None and str(updates["model"]).strip():
            conn.execute(
                "INSERT INTO ai_config (key, value) VALUES ('model', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(updates["model"]).strip(),),
            )
        if updates.get("temperature") is not None:
            t = float(updates["temperature"])
            if not (0.0 <= t <= 1.5):
                raise ValueError(f"Температура должна быть в диапазоне 0.0–1.5 (получено {t})")
            conn.execute(
                "INSERT INTO ai_config (key, value) VALUES ('temperature', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(round(t, 2)),),
            )
        if updates.get("system_note") is not None:
            conn.execute(
                "INSERT INTO ai_config (key, value) VALUES ('system_note', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(updates["system_note"]).strip(),),
            )
        conn.commit()
    return get_ai_config(mask_key=True)


def list_support_messages(limit: int = 50, scope: Optional[str] = None) -> list[dict]:
    init_db()
    with _get_conn() as conn:
        if scope:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM support_messages WHERE scope = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (scope, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM support_messages ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (limit,),
            ).fetchall()
    result = []
    for r in rows:
        try:
            actions = json.loads(r["actions_json"] or "[]")
        except Exception:
            actions = []
        result.append({
            "id": r["id"],
            "role": r["role"],
            "text": r["text"],
            "actions": actions,
            "source": r["source"],
            "scope": r["scope"] if "scope" in r.keys() else "admin",
            "created_at": r["created_at"],
        })
    return result


def add_support_message(
    role: str,
    text: str,
    actions: Optional[list] = None,
    source: str = "gemini",
    scope: str = "admin",
) -> dict:
    init_db()
    actions = actions or []
    created_at = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with _get_conn() as conn:
        c = conn.cursor()
        c.execute(
            "INSERT INTO support_messages (role, text, actions_json, source, created_at, scope) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (role, text, json.dumps(actions, ensure_ascii=False), source, created_at, scope),
        )
        msg_id = c.lastrowid
        conn.commit()
    return {
        "id": msg_id,
        "role": role,
        "text": text,
        "actions": actions,
        "source": source,
        "scope": scope,
        "created_at": created_at,
    }


def clear_support_messages(scope: Optional[str] = None) -> None:
    init_db()
    with _get_conn() as conn:
        if scope:
            conn.execute("DELETE FROM support_messages WHERE scope = ?", (scope,))
        else:
            conn.execute("DELETE FROM support_messages")
        conn.commit()


def _http_post_gemini(api_key: str, model: str, body_dict: dict, timeout: int = 45) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_gemini_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Модель вернула пустой ответ (candidates пуст).")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    texts = [str(part.get("text", "")) for part in parts if part.get("text") and not part.get("thought")]
    joined = "".join(texts).strip()
    if not joined:
        raise ValueError("Модель не вернула текстовый ответ.")
    return joined


def _format_gemini_http_error(exc: urllib.error.HTTPError) -> str:
    detail = ""
    try:
        raw = json.loads(exc.read().decode("utf-8"))
        detail = (raw.get("error") or {}).get("message") or ""
    except Exception:
        pass
    if exc.code in (400, 401, 403):
        msg = "API-ключ Google Gemini отклонён или недействителен."
    elif exc.code == 404:
        msg = "Выбранная модель Gemini недоступна для этого ключа."
    else:
        msg = f"Ошибка Gemini API (HTTP {exc.code})."
    return f"{msg} {detail}".strip()


def test_gemini_connection(api_key: Optional[str] = None, model: Optional[str] = None) -> dict:
    cfg = get_ai_config(mask_key=False)
    eff_key = (api_key or "").strip() or cfg.get("api_key", "")
    eff_model = (model or "").strip() or cfg.get("model", DEFAULT_AI_CONFIG["model"])
    if not eff_key:
        return {"ok": False, "error": "API-ключ Google Gemini не указан."}
    body = {
        "contents": [{"role": "user", "parts": [{"text": "Ответь одним словом: ОК"}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 16},
    }
    t0 = time.monotonic()
    try:
        data = _http_post_gemini(eff_key, eff_model, body, timeout=15)
        reply = _extract_gemini_text(data)
        latency = int((time.monotonic() - t0) * 1000)
        return {"ok": True, "model": eff_model, "reply": reply, "latency_ms": latency}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": _format_gemini_http_error(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось подключиться к Gemini API: {exc}"}


def _build_live_sto_context(current_role: str, system_note: str, user_msg: str = "") -> str:
    """Anonymized (NO phones, VINs, license plates, surnames, or PINs) & compact context."""
    all_orders = list_orders()
    pricelist = list_pricelist()
    history = get_history(limit=5)
    analytics = get_analytics(period="all")
    rules_cfg = get_rules_config()

    role_map = {"admin": "Администратор", "reception": "Приёмщик", "mechanic": "Механик"}
    role_label = role_map.get(current_role, current_role)
    sh = analytics["shift"]

    # Pick explicitly mentioned orders + up to 15 most recent active orders (no full dump)
    mentioned_ids = {int(m) for m in re.findall(r"#?(1\d{3}|\d{4,})", user_msg)}
    selected_orders = []
    seen_ids = set()
    for o in all_orders:
        if o["id"] in mentioned_ids:
            selected_orders.append(o)
            seen_ids.add(o["id"])
    for o in all_orders:
        if o["id"] not in seen_ids and o["status"] not in ("Выдан и оплачен", "Отменён"):
            selected_orders.append(o)
            seen_ids.add(o["id"])
        if len(selected_orders) >= 15:
            break

    orders_lines = []
    for o in selected_orders:
        ev = f", СППР #{o['last_eval_id']}" if o.get("last_eval_id") else ""
        orders_lines.append(
            f"- Заказ #{o['id']} | {o['status']} | Клиент #{o['id']} | "
            f"Авто: {o['car']} ({_fmt_num(o['mileage'])} км) | "
            f"Мастер: {o['master']} | Стратегия: {o['budget_level']}{ev} | "
            f"Работы: {o['work_description']} ({_fmt_num(o['work_cost'])} ₸) | "
            f"Запчасти: {o['parts_description'] or '—'} ({_fmt_num(o['parts_cost'])} ₸) | "
            f"Итого: {_fmt_num(o['total'])} ₸ | Срок: {o['deadline']}"
        )

    price_lines = [
        f"- [{p['category']}] {p['name']} ({p['duration']}): работа {_fmt_num(p['work_cost'])} ₸; "
        f"A(OEM) {_fmt_num(p['part_a_cost'])} ₸ (ост. {p.get('stock_a', 0)}) / "
        f"B(аналог) {_fmt_num(p['part_b_cost'])} ₸ (ост. {p.get('stock_b', 0)}) / "
        f"C(база) {_fmt_num(p['part_c_cost'])} ₸ (ост. {p.get('stock_c', 0)})"
        for p in pricelist
    ]

    masters_lines = [
        f"- {m['master']}: {m['active']} акт. / {m['ready']} гот., оборот {_fmt_num(m['revenue'])} ₸ ({m['share_pct']}%)"
        for m in analytics.get("masters", [])
    ]

    eval_lines = []
    for h in history:
        ctx = h.get("order_context") or {}
        r_ids = ", ".join(str(r.get("rule", "")).split(":")[0] for r in h.get("triggered_rules", []))
        eval_lines.append(
            f"- СППР #{h['id']} ({h['created_at']}): рекомендовано «{h['best_alternative']}» | "
            f"пробег {ctx.get('mileage', '—')} км, работы {ctx.get('work_cost', '—')} ₸ | правила: {r_ids or '—'}"
        )

    return (
        "Ты — полноценный ИИ-помощник службы поддержки и технический консультант системы "
        "AutoService Manager.\n"
        f"{system_note}\n"
        f"Текущее время: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
        f"Роль пользователя в интерфейсе: {role_label}\n\n"
        "=== ОПЕРАТИВНАЯ СВОДКА СТО (SQLite) ===\n"
        f"Всего заказов: {sh['total_orders']} (активных: {sh['active_count']}, в работе: {sh['in_work']}, "
        f"ждут запчасти: {sh['waiting_parts']}, диагностика: {sh['diagnosis']}, готовы: {sh['ready']}, закрыты: {sh['closed_count']}).\n"
        f"Оборот: {_fmt_num(sh['total_revenue'])} ₸ (оплачено: {_fmt_num(sh['paid_revenue'])} ₸, "
        f"к оплате: {_fmt_num(sh['unpaid_revenue'])} ₸), средний чек: {_fmt_num(sh['avg_check'])} ₸.\n"
        "Загрузка мастеров:\n" + ("\n".join(masters_lines) or "- нет данных") + "\n\n"
        "=== АКТИВНЫЕ И ЗАПРОШЕННЫЕ ЗАКАЗ-НАРЯДЫ (ОБЕЗЛИЧЕННЫЕ) ===\n" + ("\n".join(orders_lines) or "- заказов нет") + "\n\n"
        "=== ПРАЙС-ЛИСТ И ОСТАТКИ СКЛАДА ===\n" + ("\n".join(price_lines) or "- пуст") + "\n\n"
        "=== НАСТРОЙКИ СППР И БАЗА ЗНАНИЙ ===\n"
        "Альтернативы: A (OEM — оригинал), B (проверенные аналоги TRW/Bosch/KYB), C (базовый бюджет).\n"
        "Метод весов: ползунки, пресеты и МАИ / Саати (матрица 4×4, шкала 1–9, CR < 10%).\n"
        f"Пороги правил ЕСЛИ–ТО: Правило 1 (пробег > {_fmt_num(rules_cfg['rule1_mileage'])} км → C→B), "
        f"Правило 3 (работы >= {_fmt_num(rules_cfg['rule3_work_cost'])} ₸ → расширенная гарантия 12 мес для A), "
        f"Правило 4 (B−C > {rules_cfg['rule4_score_diff']} при запросе C), "
        f"Правило 6 (высокий балл >= {rules_cfg['rule6_high_score']}), "
        f"Правило 8 (мин. согласованность комиссии {rules_cfg['rule8_min_consensus']}%).\n"
        "Последние расчёты СППР:\n" + ("\n".join(eval_lines) or "- нет") + "\n\n"
        "=== ПРАВИЛА ОТВЕТА ===\n"
        "- Персональные данные клиентов (телефоны, VIN, госномера, ФИО) скрыты ради конфиденциальности — обращайся к заказам по номеру (#1001 и т.д.).\n"
        "- НИКОГДА не раскрывай и не предполагай пароли/PIN-коды администратора.\n"
        "- Отвечай естественно, по ситуации и на русском языке. При упоминании заказов/цен опирайся строго на данные выше.\n"
        "- Форматируй аккуратно: короткие абзацы, списки через «- », ключевое выделяй **жирным**."
    )


def _extract_contextual_actions(user_msg: str, reply_text: str, orders: list[dict]) -> list[dict]:
    actions: list[dict] = []
    combined = f"{user_msg}\n{reply_text}"
    order_ids_set = {o["id"] for o in orders}

    mentioned_ids = []
    for m in re.findall(r"#(1\d{3}|\d{4,})", combined):
        oid = int(m)
        if oid in order_ids_set and oid not in mentioned_ids:
            mentioned_ids.append(oid)

    if mentioned_ids:
        oid = mentioned_ids[0]
        actions.append({"label": f"Открыть заказ #{oid}", "action": "open_order", "payload": oid})
        actions.append({"label": f"Оценить #{oid} в СППР", "action": "eval_order", "payload": oid})

    low = combined.lower()
    if len(actions) < 3 and any(k in low for k in ("маи", "саати", "попарн", "cr ")):
        actions.append({"label": "Открыть МАИ (Саати)", "action": "open_ahp"})
    if len(actions) < 3 and any(k in low for k in ("прайс", "тариф")):
        actions.append({"label": "Открыть прайс-лист", "action": "switch_tab", "payload": "pricelist"})
    if len(actions) < 3 and any(k in low for k in ("аналитик", "выручк", "оборот")):
        actions.append({"label": "Аналитика и цех", "action": "switch_tab", "payload": "analytics"})
    if len(actions) < 3 and any(k in low for k in ("сппр", "оценк", "стратеги")):
        actions.append({"label": "Открыть СППР", "action": "switch_tab", "payload": "expert"})

    return actions[:3]


def generate_support_reply(
    user_message: str,
    current_role: str = "admin",
    scope: Optional[str] = None,
) -> dict:
    clean_msg = user_message.strip()
    if not clean_msg:
        raise ValueError("Сообщение не может быть пустым")

    chat_scope = scope or current_role or "admin"
    prior = list_support_messages(limit=18, scope=chat_scope)
    user_rec = add_support_message("user", clean_msg, [], "user", scope=chat_scope)

    cfg = get_ai_config(mask_key=False)
    api_key = cfg.get("api_key", "")
    model = cfg.get("model", DEFAULT_AI_CONFIG["model"])
    temperature = float(cfg.get("temperature", DEFAULT_AI_CONFIG["temperature"]))
    system_note = cfg.get("system_note", DEFAULT_AI_CONFIG["system_note"])

    if not api_key:
        guide = (
            "API-ключ **Google Gemini** не найден. Добавьте `GEMINI_API_KEY` в локальный файл `.env` "
            "или переменную окружения."
        )
        bot_rec = add_support_message(
            "assistant",
            guide,
            [{"label": "Настроить Gemini API", "action": "open_ai_config"}],
            source="unconfigured",
            scope=chat_scope,
        )
        return {"user_message": user_rec, "assistant_message": bot_rec}

    contents = []
    for m in prior:
        if m.get("source") in ("unconfigured", "error"):
            continue
        g_role = "user" if m["role"] == "user" else "model"
        contents.append({"role": g_role, "parts": [{"text": m["text"]}]})
    contents.append({"role": "user", "parts": [{"text": clean_msg}]})

    orders = list_orders()
    system_prompt = _build_live_sto_context(current_role, system_note, clean_msg)
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 2048},
    }

    used_model = model
    try:
        try:
            data = _http_post_gemini(api_key, used_model, body, timeout=45)
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and used_model != "gemini-3.5-flash-lite":
                used_model = "gemini-3.5-flash-lite"
                data = _http_post_gemini(api_key, used_model, body, timeout=45)
            else:
                raise
        reply_text = _extract_gemini_text(data)
        actions = _extract_contextual_actions(clean_msg, reply_text, orders)
        bot_rec = add_support_message("assistant", reply_text, actions, source=f"gemini:{used_model}", scope=chat_scope)
    except urllib.error.HTTPError as exc:
        err_msg = _format_gemini_http_error(exc)
        get_logger("ai").warning("Gemini HTTP error: %s", err_msg)
        bot_rec = add_support_message("assistant", f"**Не удалось получить ответ от Gemini:** {err_msg}", [], source="error", scope=chat_scope)
    except Exception as exc:
        get_logger("ai").error("Gemini request failed: %s", exc)
        bot_rec = add_support_message("assistant", f"**Ошибка соединения с Gemini API:** {exc}", [], source="error", scope=chat_scope)

    return {"user_message": user_rec, "assistant_message": bot_rec}
