from datetime import datetime, timedelta
import json
import sqlite3
from typing import Optional

from services.db import (
    DB_PATH,
    _get_conn,
    init_db,
    is_db_in_onedrive,
    list_db_backups,
    log_audit,
)

ORDER_STATUSES = [
    "Диагностика",
    "В работе",
    "Ожидает запчасти",
    "Готов к выдаче",
    "Выдан и оплачен",
    "Отменён",
]


def _actor_tuple(actor: Optional[dict]) -> tuple[str, str]:
    if not actor:
        return ("system", "Система")
    return (str(actor.get("role", "system")), str(actor.get("display_name") or actor.get("name") or "Система"))


def _compute_items_totals(items: list[dict], discount_pct: float = 0.0) -> tuple[int, int, int, str, str, list[dict]]:
    work_cost = 0
    parts_cost = 0
    work_descs = []
    part_descs = []
    normalized = []
    for it in items:
        itype = "part" if it.get("item_type") == "part" else "work"
        desc = str(it.get("description", "")).strip()
        qty = max(0.01, float(it.get("qty", 1)))
        unit_price = max(0, int(round(float(it.get("unit_price", 0)))))
        total_price = int(round(qty * unit_price))
        sku = str(it.get("sku", "")).strip()
        normalized.append({
            "item_type": itype,
            "description": desc or ("Запчасть" if itype == "part" else "Работа"),
            "qty": round(qty, 2),
            "unit_price": unit_price,
            "total_price": total_price,
            "sku": sku,
        })
        if itype == "work":
            work_cost += total_price
            if desc:
                work_descs.append(desc)
        else:
            parts_cost += total_price
            if desc:
                part_descs.append(desc)

    subtotal = work_cost + parts_cost
    disc = max(0.0, min(100.0, float(discount_pct or 0.0)))
    total = int(round(subtotal * (1.0 - disc / 100.0)))
    return (
        work_cost,
        parts_cost,
        total,
        "; ".join(work_descs),
        "; ".join(part_descs),
        normalized,
    )


def _attach_items(conn: sqlite3.Connection, orders: list[dict]) -> list[dict]:
    if not orders:
        return orders
    ids = [o["id"] for o in orders]
    placeholders = ",".join("?" for _ in ids)
    item_rows = conn.execute(
        f"SELECT * FROM order_items WHERE order_id IN ({placeholders}) ORDER BY id ASC",
        ids,
    ).fetchall()
    by_order: dict[int, list[dict]] = {oid: [] for oid in ids}
    for r in item_rows:
        by_order[r["order_id"]].append(dict(r))
    for o in orders:
        o["items"] = by_order.get(o["id"], [])
    return orders


# ---------------- Masters CRUD ----------------

def list_masters(active_only: bool = True) -> list[dict]:
    init_db()
    with _get_conn() as conn:
        if active_only:
            rows = conn.execute("SELECT * FROM masters WHERE active = 1 ORDER BY id ASC").fetchall()
        else:
            rows = conn.execute("SELECT * FROM masters ORDER BY active DESC, id ASC").fetchall()
    return [dict(r) for r in rows]


def create_master(data: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    name = str(data["name"]).strip()
    specialty = str(data.get("specialty") or "Механик").strip()
    phone = str(data.get("phone") or "").strip()
    with _get_conn() as conn:
        existing = conn.execute("SELECT * FROM masters WHERE name = ?", (name,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE masters SET specialty = ?, phone = ?, active = 1 WHERE id = ?",
                (specialty, phone, existing["id"]),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM masters WHERE id = ?", (existing["id"],)).fetchone()
            out = dict(row)
        else:
            cur = conn.execute(
                "INSERT INTO masters (name, specialty, phone, active) VALUES (?, ?, ?, 1)",
                (name, specialty, phone),
            )
            conn.commit()
            out = {"id": cur.lastrowid, "name": name, "specialty": specialty, "phone": phone, "active": 1}
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "master_upsert", "master", out["id"], {"name": name})
    return out


def update_master(mid: int, data: dict, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM masters WHERE id = ?", (mid,)).fetchone()
        if not row:
            return None
        name = str(data["name"]).strip() if data.get("name") is not None else row["name"]
        specialty = str(data["specialty"]).strip() if data.get("specialty") is not None else row["specialty"]
        phone = str(data["phone"]).strip() if data.get("phone") is not None else row["phone"]
        active = int(bool(data["active"])) if data.get("active") is not None else int(row["active"])
        conn.execute(
            "UPDATE masters SET name = ?, specialty = ?, phone = ?, active = ? WHERE id = ?",
            (name, specialty, phone, active, mid),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM masters WHERE id = ?", (mid,)).fetchone()
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "master_update", "master", mid, {"name": name, "active": bool(active)})
    return dict(updated)


def delete_master(mid: int, actor: Optional[dict] = None) -> bool:
    init_db()
    with _get_conn() as conn:
        cur = conn.execute("UPDATE masters SET active = 0 WHERE id = ? AND active = 1", (mid,))
        conn.commit()
        ok = cur.rowcount > 0
    if ok:
        ar, an = _actor_tuple(actor)
        log_audit(ar, an, "master_deactivate", "master", mid, {})
    return ok


# ---------------- Vehicle / Client Lookup ----------------

def lookup_vehicle_history(query: str) -> list[dict]:
    init_db()
    q = (query or "").strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT id, client, phone, car, plate, vin, mileage, status, total, created_at "
            "FROM orders WHERE deleted_at IS NULL AND (plate LIKE ? OR vin LIKE ? OR client LIKE ?) "
            "ORDER BY id DESC LIMIT 10",
            (like, like, like),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------- Orders CRUD ----------------

def list_orders(
    q: Optional[str] = None,
    status: Optional[str] = None,
    master: Optional[str] = None,
    sort_by: str = "id",
    sort_dir: str = "desc",
    page: Optional[int] = None,
    page_size: int = 10,
    include_deleted: bool = False,
):
    init_db()
    where = []
    params: list = []

    if not include_deleted:
        where.append("deleted_at IS NULL")
    if q and q.strip():
        qv = q.strip()
        like = f"%{qv}%"
        like_no_hash = f"%{qv.lstrip('#')}%"
        where.append("(CAST(id AS TEXT) LIKE ? OR client LIKE ? OR plate LIKE ? OR car LIKE ? OR vin LIKE ?)")
        params.extend([like_no_hash, like, like, like, like])
    if status and status.strip():
        where.append("status = ?")
        params.append(status.strip())
    if master and master.strip():
        where.append("master = ?")
        params.append(master.strip())

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    allowed_sorts = {"id", "total", "mileage", "status", "created_iso"}
    col = sort_by if sort_by in allowed_sorts else "id"
    direction = "ASC" if str(sort_dir).lower() == "asc" else "DESC"

    with _get_conn() as conn:
        if page is None:
            rows = conn.execute(
                f"SELECT * FROM orders{where_sql} ORDER BY {col} {direction}",
                params,
            ).fetchall()
            orders = [dict(r) for r in rows]
            return _attach_items(conn, orders)

        total = conn.execute(f"SELECT COUNT(*) FROM orders{where_sql}", params).fetchone()[0]
        p_size = max(1, min(100, int(page_size)))
        total_pages = max(1, (total + p_size - 1) // p_size)
        curr_page = max(1, min(int(page), total_pages))
        offset = (curr_page - 1) * p_size
        rows = conn.execute(
            f"SELECT * FROM orders{where_sql} ORDER BY {col} {direction} LIMIT ? OFFSET ?",
            [*params, p_size, offset],
        ).fetchall()
        orders = _attach_items(conn, [dict(r) for r in rows])
        return {
            "items": orders,
            "total": total,
            "page": curr_page,
            "page_size": p_size,
            "total_pages": total_pages,
        }


def create_order(data: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    now = datetime.now()
    discount_pct = float(data.get("discount_pct") or 0.0)
    raw_items = data.get("items")

    if raw_items:
        work_cost, parts_cost, total, w_desc, p_desc, norm_items = _compute_items_totals(raw_items, discount_pct)
        work_description = w_desc or str(data.get("work_description") or "Первичная диагностика")
        parts_description = p_desc
    else:
        work_cost = max(0, int(data.get("work_cost", 0)))
        parts_cost = max(0, int(data.get("parts_cost", 0)))
        work_description = str(data.get("work_description") or "Первичная диагностика").strip()
        parts_description = str(data.get("parts_description") or "").strip()
        subtotal = work_cost + parts_cost
        total = int(round(subtotal * (1.0 - max(0.0, min(100.0, discount_pct)) / 100.0)))
        norm_items = []
        if work_description or work_cost:
            norm_items.append({
                "item_type": "work",
                "description": work_description,
                "qty": 1,
                "unit_price": work_cost,
                "total_price": work_cost,
                "sku": "",
            })
        if parts_description or parts_cost:
            norm_items.append({
                "item_type": "part",
                "description": parts_description or "Запчасти",
                "qty": 1,
                "unit_price": parts_cost,
                "total_price": parts_cost,
                "sku": "",
            })

    order = {
        "client": str(data["client"]).strip(),
        "phone": str(data["phone"]).strip(),
        "car": str(data["car"]).strip(),
        "plate": str(data["plate"]).strip().upper(),
        "vin": str(data["vin"]).strip().upper(),
        "mileage": max(0, int(data["mileage"])),
        "master": str(data["master"]).strip(),
        "budget_level": str(data["budget_level"]).strip(),
        "status": "В работе",
        "work_description": work_description,
        "work_cost": work_cost,
        "parts_description": parts_description,
        "parts_cost": parts_cost,
        "total": total,
        "deadline": str(data.get("deadline") or "—").strip() or "—",
        "created_at": now.strftime("%d.%m.%Y, %H:%M"),
        "created_iso": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "closed_at": None,
        "payment_method": str(data.get("payment_method") or "Не оплачен"),
        "paid_amount": max(0, int(data.get("paid_amount") or 0)),
        "discount_pct": round(max(0.0, min(100.0, discount_pct)), 2),
        "last_eval_id": None,
        "deleted_at": None,
    }
    with _get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO orders (
                client, phone, car, plate, vin, mileage, master,
                budget_level, status, work_description, work_cost,
                parts_description, parts_cost, total, deadline, created_at,
                created_iso, closed_at, payment_method, paid_amount, discount_pct,
                last_eval_id, deleted_at
            ) VALUES (
                :client, :phone, :car, :plate, :vin, :mileage, :master,
                :budget_level, :status, :work_description, :work_cost,
                :parts_description, :parts_cost, :total, :deadline, :created_at,
                :created_iso, :closed_at, :payment_method, :paid_amount, :discount_pct,
                :last_eval_id, :deleted_at
            )
        """, order)
        oid = c.lastrowid
        order["id"] = oid
        for it in norm_items:
            c.execute(
                "INSERT INTO order_items (order_id, item_type, description, qty, unit_price, total_price, sku) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (oid, it["item_type"], it["description"], it["qty"], it["unit_price"], it["total_price"], it["sku"]),
            )
        conn.commit()
        order = _attach_items(conn, [order])[0]

    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "order_create", "order", order["id"], {"total": order["total"], "car": order["car"]})
    return order


def update_order(oid: int, updates: dict, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    allowed_fields = {
        "client", "phone", "car", "plate", "vin", "mileage", "master",
        "budget_level", "status", "work_description", "work_cost",
        "parts_description", "parts_cost", "deadline", "last_eval_id",
        "payment_method", "paid_amount", "discount_pct",
    }
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if not row:
            return None
        current = dict(row)
        before_total = current["total"]
        before_status = current["status"]

        for k, v in updates.items():
            if k in allowed_fields and v is not None:
                current[k] = v

        if "items" in updates and updates["items"] is not None:
            w_cost, p_cost, tot, w_desc, p_desc, norm_items = _compute_items_totals(
                updates["items"], float(current.get("discount_pct") or 0.0)
            )
            current["work_cost"] = w_cost
            current["parts_cost"] = p_cost
            current["total"] = tot
            if w_desc:
                current["work_description"] = w_desc
            current["parts_description"] = p_desc
            conn.execute("DELETE FROM order_items WHERE order_id = ?", (oid,))
            for it in norm_items:
                conn.execute(
                    "INSERT INTO order_items (order_id, item_type, description, qty, unit_price, total_price, sku) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (oid, it["item_type"], it["description"], it["qty"], it["unit_price"], it["total_price"], it["sku"]),
                )
        else:
            subtotal = int(current["work_cost"]) + int(current["parts_cost"])
            disc = max(0.0, min(100.0, float(current.get("discount_pct") or 0.0)))
            current["total"] = int(round(subtotal * (1.0 - disc / 100.0)))

        if current["status"] == "Выдан и оплачен":
            if not current.get("closed_at"):
                current["closed_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            if int(current.get("paid_amount") or 0) == 0:
                current["paid_amount"] = current["total"]
        elif current["status"] != "Выдан и оплачен" and before_status == "Выдан и оплачен":
            current["closed_at"] = None

        conn.execute("""
            UPDATE orders SET
                client = :client, phone = :phone, car = :car, plate = :plate,
                vin = :vin, mileage = :mileage, master = :master,
                budget_level = :budget_level, status = :status,
                work_description = :work_description, work_cost = :work_cost,
                parts_description = :parts_description, parts_cost = :parts_cost,
                total = :total, deadline = :deadline, last_eval_id = :last_eval_id,
                closed_at = :closed_at, payment_method = :payment_method,
                paid_amount = :paid_amount, discount_pct = :discount_pct
            WHERE id = :id
        """, current)
        conn.commit()
        result = _attach_items(conn, [current])[0]

    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "order_update", "order", oid, {
        "old_total": before_total,
        "new_total": result["total"],
        "old_status": before_status,
        "new_status": result["status"],
    })
    return result


def update_order_status(oid: int, status: str, actor: Optional[dict] = None) -> Optional[dict]:
    return update_order(oid, {"status": status}, actor=actor)


def delete_order(oid: int, actor: Optional[dict] = None) -> bool:
    """Soft delete order so history and audit remain intact."""
    init_db()
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with _get_conn() as conn:
        cur = conn.execute(
            "UPDATE orders SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
            (now_iso, oid),
        )
        conn.commit()
        ok = cur.rowcount > 0
    if ok:
        ar, an = _actor_tuple(actor)
        log_audit(ar, an, "order_soft_delete", "order", oid, {})
    return ok


def restore_order(oid: int, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        cur = conn.execute("UPDATE orders SET deleted_at = NULL WHERE id = ?", (oid,))
        if cur.rowcount == 0:
            return None
        conn.commit()
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        out = _attach_items(conn, [dict(row)])[0]
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "order_restore", "order", oid, {})
    return out


# ---------------- Pricelist CRUD + Inventory ----------------

def list_pricelist() -> list[dict]:
    init_db()
    with _get_conn() as conn:
        rows = conn.execute("SELECT * FROM pricelist ORDER BY category, id").fetchall()
        return [dict(r) for r in rows]


def create_pricelist_item(data: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    item = {
        "category": str(data["category"]).strip(),
        "name": str(data["name"]).strip(),
        "work_cost": int(data.get("work_cost", 0)),
        "part_a_cost": int(data.get("part_a_cost", 0)),
        "part_b_cost": int(data.get("part_b_cost", 0)),
        "part_c_cost": int(data.get("part_c_cost", 0)),
        "duration": str(data.get("duration") or "—").strip(),
        "parts_hint": str(data.get("parts_hint", "")).strip(),
        "stock_a": max(0, int(data.get("stock_a", 2))),
        "stock_b": max(0, int(data.get("stock_b", 6))),
        "stock_c": max(0, int(data.get("stock_c", 8))),
    }
    with _get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO pricelist (
                category, name, work_cost, part_a_cost, part_b_cost,
                part_c_cost, duration, parts_hint, stock_a, stock_b, stock_c
            ) VALUES (
                :category, :name, :work_cost, :part_a_cost, :part_b_cost,
                :part_c_cost, :duration, :parts_hint, :stock_a, :stock_b, :stock_c
            )
        """, item)
        item["id"] = c.lastrowid
        conn.commit()
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "pricelist_create", "pricelist", item["id"], {"name": item["name"]})
    return item


def update_pricelist_item(item_id: int, updates: dict, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    allowed = {
        "category", "name", "work_cost", "part_a_cost", "part_b_cost",
        "part_c_cost", "duration", "parts_hint", "stock_a", "stock_b", "stock_c",
    }
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM pricelist WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return None
        curr = dict(row)
        for k, v in updates.items():
            if k in allowed and v is not None:
                curr[k] = v
        conn.execute("""
            UPDATE pricelist SET
                category = :category, name = :name, work_cost = :work_cost,
                part_a_cost = :part_a_cost, part_b_cost = :part_b_cost,
                part_c_cost = :part_c_cost, duration = :duration,
                parts_hint = :parts_hint, stock_a = :stock_a,
                stock_b = :stock_b, stock_c = :stock_c
            WHERE id = :id
        """, curr)
        conn.commit()
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "pricelist_update", "pricelist", item_id, {"name": curr["name"]})
    return curr


def delete_pricelist_item(item_id: int, actor: Optional[dict] = None) -> bool:
    init_db()
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM pricelist WHERE id = ?", (item_id,))
        conn.commit()
        ok = cur.rowcount > 0
    if ok:
        ar, an = _actor_tuple(actor)
        log_audit(ar, an, "pricelist_delete", "pricelist", item_id, {})
    return ok


# ---------------- Period-Aware Analytics ----------------

def _period_cutoff(period: str) -> Optional[str]:
    now = datetime.now()
    if period == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")
    if period == "week":
        return (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    if period == "month":
        return (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S")
    return None


def get_analytics(period: str = "all") -> dict:
    init_db()
    cutoff = _period_cutoff(period)
    with _get_conn() as conn:
        if cutoff:
            orders = [dict(r) for r in conn.execute(
                "SELECT * FROM orders WHERE deleted_at IS NULL AND created_iso >= ?", (cutoff,)
            ).fetchall()]
        else:
            orders = [dict(r) for r in conn.execute(
                "SELECT * FROM orders WHERE deleted_at IS NULL"
            ).fetchall()]
        deleted_count = conn.execute("SELECT COUNT(*) FROM orders WHERE deleted_at IS NOT NULL").fetchone()[0]
        eval_rows = conn.execute("SELECT best_alternative, triggered_rules_json FROM evaluations").fetchall()

    total_orders = len(orders)
    status_counts = {s: 0 for s in ORDER_STATUSES}
    budget_counts = {"A": 0, "B": 0, "C": 0}
    work_revenue = 0
    parts_revenue = 0
    paid_revenue = 0
    unpaid_revenue = 0
    master_map = {}

    for o in orders:
        st = o["status"]
        status_counts[st] = status_counts.get(st, 0) + 1
        bl = str(o.get("budget_level", "")).strip()
        key = bl[:1] if bl[:1] in budget_counts else "B"
        budget_counts[key] += 1
        w = int(o.get("work_cost", 0))
        p = int(o.get("parts_cost", 0))
        tot = int(o.get("total", w + p))
        paid = int(o.get("paid_amount") or 0)
        work_revenue += w
        parts_revenue += p
        if st != "Отменён":
            paid_revenue += min(paid, tot) if paid > 0 else (tot if st == "Выдан и оплачен" else 0)
            unpaid_revenue += max(0, tot - (min(paid, tot) if paid > 0 else (tot if st == "Выдан и оплачен" else 0)))

        m = o.get("master") or "Не назначен"
        if m not in master_map:
            master_map[m] = {"master": m, "total": 0, "active": 0, "ready": 0, "closed": 0, "revenue": 0}
        master_map[m]["total"] += 1
        if st == "Готов к выдаче":
            master_map[m]["ready"] += 1
        elif st in ("Выдан и оплачен", "Отменён"):
            master_map[m]["closed"] += 1
        else:
            master_map[m]["active"] += 1
        if st != "Отменён":
            master_map[m]["revenue"] += tot

    total_revenue = work_revenue + parts_revenue
    masters = []
    for info in sorted(master_map.values(), key=lambda x: (-x["revenue"], x["master"])):
        info["share_pct"] = round((info["revenue"] / total_revenue) * 100, 1) if total_revenue else 0.0
        masters.append(info)

    winner_counts = {"A": 0, "B": 0, "C": 0}
    rule_counts = {}
    for er in eval_rows:
        ba = str(er["best_alternative"] or "").strip()
        if ba[:1] in winner_counts:
            winner_counts[ba[:1]] += 1
        try:
            tr_list = json.loads(er["triggered_rules_json"] or "[]")
        except Exception:
            tr_list = []
        for tr in tr_list:
            rule_id = str(tr.get("rule", "")).split(":")[0].strip()
            if rule_id:
                rule_counts[rule_id] = rule_counts.get(rule_id, 0) + 1

    top_rules = [
        {"rule_id": rid, "count": cnt}
        for rid, cnt in sorted(rule_counts.items(), key=lambda x: (-x[1], x[0]))
    ]

    closed_count = status_counts.get("Выдан и оплачен", 0) + status_counts.get("Отменён", 0)
    return {
        "period": period,
        "shift": {
            "total_orders": total_orders,
            "in_work": status_counts.get("В работе", 0),
            "waiting_parts": status_counts.get("Ожидает запчасти", 0),
            "diagnosis": status_counts.get("Диагностика", 0),
            "ready": status_counts.get("Готов к выдаче", 0),
            "closed_count": closed_count,
            "deleted_count": deleted_count,
            "active_count": total_orders - status_counts.get("Готов к выдаче", 0) - closed_count,
            "total_revenue": total_revenue,
            "work_revenue": work_revenue,
            "parts_revenue": parts_revenue,
            "paid_revenue": paid_revenue,
            "unpaid_revenue": unpaid_revenue,
            "avg_check": round(total_revenue / total_orders) if total_orders else 0,
        },
        "masters": masters,
        "status_counts": status_counts,
        "budget_counts": budget_counts,
        "expert_stats": {
            "total_evaluations": len(eval_rows),
            "winner_counts": winner_counts,
            "top_rules": top_rules,
        },
        "db_info": {
            "in_onedrive": is_db_in_onedrive(),
            "db_path": str(DB_PATH),
            "backups_count": len(list_db_backups()),
        },
    }
