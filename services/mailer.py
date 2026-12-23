"""Email delivery & report formatting service (real SMTP + safe local outbox fallback)."""

from datetime import datetime
from email.message import EmailMessage
import os
from pathlib import Path
import smtplib
from typing import Optional

from services.crm import get_analytics, list_orders
from services.db import (
    LOG_DIR,
    _get_conn,
    get_app_settings,
    init_db,
    log_audit,
    validate_email_address,
)
from services.sppr import get_evaluation, get_history

OUTBOX_DIR = LOG_DIR / "outbox"


def _actor_tuple(actor: Optional[dict]) -> tuple[str, str]:
    if not actor:
        return ("system", "Система")
    return (
        str(actor.get("role", "system")),
        str(actor.get("display_name") or actor.get("name") or "Система"),
    )


def _record_outbox(
    recipient: str,
    subject: str,
    report_type: str,
    body_text: str,
    status: str,
    delivery_mode: str,
    error_message: str = "",
    actor_name: str = "",
) -> dict:
    created_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    preview = (body_text or "").strip().replace("\r", "")[:320]
    with _get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO email_outbox "
            "(created_at, recipient, subject, report_type, body_preview, status, delivery_mode, error_message, actor_name) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (created_at, recipient, subject, report_type, preview, status, delivery_mode, error_message, actor_name),
        )
        oid = cur.lastrowid
        conn.commit()
    return {
        "id": oid,
        "created_at": created_at,
        "recipient": recipient,
        "subject": subject,
        "report_type": report_type,
        "status": status,
        "delivery_mode": delivery_mode,
        "error_message": error_message,
        "actor_name": actor_name,
    }


def list_email_outbox(limit: int = 30) -> list[dict]:
    init_db()
    lim = max(1, min(200, int(limit)))
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM email_outbox ORDER BY id DESC LIMIT ?", (lim,)
        ).fetchall()
    return [dict(r) for r in rows]


def send_email_message(
    recipient: str,
    subject: str,
    body_text: str,
    report_type: str = "general",
    actor: Optional[dict] = None,
) -> dict:
    init_db()
    clean_to = validate_email_address(recipient)
    clean_subject = str(subject or "AutoService Manager").strip()[:200]
    clean_body = str(body_text or "").strip()
    ar, an = _actor_tuple(actor)

    cfg = get_app_settings(mask_secrets=False)
    smtp_host = (cfg.get("smtp_host") or os.environ.get("SMTP_HOST") or "").strip()
    smtp_port = int(cfg.get("smtp_port") or os.environ.get("SMTP_PORT") or 587)
    smtp_user = (cfg.get("smtp_user") or os.environ.get("SMTP_USER") or "").strip()
    smtp_pass = str(cfg.get("smtp_password") or os.environ.get("SMTP_PASSWORD") or "")
    smtp_from = (cfg.get("smtp_from") or os.environ.get("SMTP_FROM") or smtp_user or "noreply@autoservice.kz").strip()
    smtp_tls = bool(cfg.get("smtp_use_tls", True))

    msg = EmailMessage()
    msg["Subject"] = clean_subject
    msg["From"] = smtp_from
    msg["To"] = clean_to
    msg.set_content(clean_body, charset="utf-8")

    file_path = ""
    if smtp_host:
        try:
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) as server:
                    if smtp_user and smtp_pass:
                        server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
                    if smtp_tls:
                        server.starttls()
                    if smtp_user and smtp_pass:
                        server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            rec = _record_outbox(
                clean_to, clean_subject, report_type, clean_body,
                status="sent_smtp", delivery_mode="smtp", actor_name=an,
            )
            log_audit(ar, an, "email_send", "email", rec["id"], {"to": clean_to, "mode": "smtp", "type": report_type})
            rec["file_path"] = ""
            return rec
        except (smtplib.SMTPException, OSError) as exc:
            err_msg = str(exc)[:300]
            _record_outbox(
                clean_to, clean_subject, report_type, clean_body,
                status="error", delivery_mode="smtp", error_message=err_msg, actor_name=an,
            )
            log_audit(ar, an, "email_error", "email", report_type, {"to": clean_to, "error": err_msg})
            raise RuntimeError(f"Ошибка отправки SMTP: {err_msg}")

    # Offline / Local Outbox fallback (writes RFC-5322 .eml file)
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    eml_path = OUTBOX_DIR / f"email_{report_type}_{stamp}.eml"
    eml_path.write_bytes(msg.as_bytes())
    file_path = str(eml_path)
    rec = _record_outbox(
        clean_to, clean_subject, report_type, clean_body,
        status="sent_local", delivery_mode="local_outbox", actor_name=an,
    )
    log_audit(ar, an, "email_send", "email", rec["id"], {"to": clean_to, "mode": "local_outbox", "type": report_type})
    rec["file_path"] = file_path
    return rec


def build_report_email(
    report_type: str,
    entity_id: Optional[int] = None,
    note: str = "",
) -> tuple[str, str]:
    init_db()
    cfg = get_app_settings(mask_secrets=True)
    comp = cfg.get("company_name") or "AutoService Manager"
    cur = cfg.get("currency_symbol") or "₸"
    footer = cfg.get("print_footer") or ""
    header_meta = " · ".join(
        p for p in [cfg.get("company_city"), cfg.get("company_address"), cfg.get("company_phone"), cfg.get("company_bin")] if p
    )

    if report_type == "order":
        all_orders = list_orders(include_deleted=False)
        order = None
        if entity_id is not None:
            order = next((o for o in all_orders if o["id"] == int(entity_id)), None)
        elif all_orders:
            order = all_orders[0]
        if not order:
            raise ValueError("Заказ-наряд не найден")

        subject = f"{comp} — Заказ-наряд #{order['id']} ({order['status']})"
        lines = [
            f"{comp} · Заказ-наряд #{order['id']}",
            header_meta,
            "-" * 52,
            f"Дата создания: {order.get('created_at', '—')}",
            f"Статус: {order.get('status', '—')}",
            f"Клиент: {order.get('client', '—')} ({order.get('phone', '—')})",
            f"Автомобиль: {order.get('car', '—')} | Госномер: {order.get('plate', '—')}",
            f"VIN: {order.get('vin', '—')} | Пробег: {order.get('mileage', 0):,} км".replace(",", " "),
            f"Ответственный мастер: {order.get('master', '—')}",
            f"Стратегия ремонта: {order.get('budget_level', '—')} | Срок: {order.get('deadline', '—')}",
            "",
            "Смета работ и запчастей:",
        ]
        items = order.get("items") or []
        if items:
            for it in items:
                kind = "Запчасть" if it.get("item_type") == "part" else "Работа"
                lines.append(
                    f"  - [{kind}] {it.get('description', '')}: {it.get('qty', 1)} x {it.get('unit_price', 0)} = {it.get('total_price', 0)} {cur}"
                )
        else:
            lines.append(f"  - Работы: {order.get('work_description', '—')} — {order.get('work_cost', 0)} {cur}")
            if order.get("parts_description") or order.get("parts_cost"):
                lines.append(f"  - Запчасти: {order.get('parts_description', '—')} — {order.get('parts_cost', 0)} {cur}")
        if order.get("discount_pct"):
            lines.append(f"Скидка: {order['discount_pct']}%")
        lines.extend([
            f"ИТОГО: {order.get('total', 0)} {cur}",
            f"Оплата: {order.get('payment_method', 'Не оплачен')} (оплачено: {order.get('paid_amount', 0)} {cur})",
        ])
    elif report_type == "evaluation":
        ev = get_evaluation(int(entity_id)) if entity_id is not None else None
        if ev is None:
            hist = get_history(limit=1)
            ev = hist[0] if hist else None
        if not ev:
            raise ValueError("Записи оценок СППР не найдены")

        subject = f"{comp} — Заключение СППР #{ev['id']}"
        lines = [
            f"{comp} · Заключение экспертной системы (СППР) #{ev['id']}",
            header_meta,
            "-" * 52,
            f"Дата расчёта: {ev.get('created_at', '—')}",
            f"Рекомендованная стратегия: {ev.get('best_alternative', '—')}",
            "",
            "Рейтинг альтернатив:",
        ]
        for r in ev.get("results") or []:
            lines.append(f"  #{r.get('rank', '?')} {r.get('name', '')}: {r.get('total_score', 0)} / 10.0")
        lines.extend(["", "Обоснование:", str(ev.get("recommendation", "")), "", "Сработавшие правила:"])
        for tr in ev.get("triggered_rules") or []:
            lines.append(f"  - {tr.get('rule', '')} -> {tr.get('action', '')}")
    elif report_type == "analytics":
        an = get_analytics(period="all")
        sh = an.get("shift") or {}
        es = an.get("expert_stats") or {}
        subject = f"{comp} — Сводка аналитики СТО"
        lines = [
            f"{comp} · Сводный аналитический отчёт",
            header_meta,
            "-" * 52,
            f"Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
            f"Всего активных заказов: {sh.get('total_orders', 0)}",
            f"Закрыто заказов: {sh.get('closed_count', 0)}",
            f"Общий оборот: {sh.get('total_revenue', 0)} {cur}",
            f"Работы: {sh.get('work_revenue', 0)} {cur} | Запчасти: {sh.get('parts_revenue', 0)} {cur}",
            f"Оплачено: {sh.get('paid_revenue', 0)} {cur} | К оплате: {sh.get('unpaid_revenue', 0)} {cur}",
            f"Средний чек: {sh.get('avg_check', 0)} {cur}",
            f"Всего расчётов СППР: {es.get('total_evaluations', 0)}",
            "",
            "Распределение заказов по статусам:",
        ]
        for st_name, cnt in (an.get("status_counts") or {}).items():
            lines.append(f"  - {st_name}: {cnt}")
    else:
        raise ValueError("Неизвестный тип отчёта")

    if note and note.strip():
        lines.extend(["", f"Комментарий: {note.strip()}"])
    if footer:
        lines.extend(["", footer])
    return subject, "\n".join(lines)
