import json
import math
import sqlite3
from datetime import datetime
from typing import Optional

from services.db import DEFAULT_RULES_CONFIG, _get_conn, init_db, log_audit

CRITERIA = [
    {"id": "cost", "name": "Экономическая выгода (Стоимость)", "weight": 0.30, "desc": "Доступность цены для клиента и рентабельность для СТО"},
    {"id": "reliability", "name": "Надёжность и ресурс детали", "weight": 0.35, "desc": "Срок службы запчасти, качество материалов и гарантия"},
    {"id": "speed", "name": "Скорость поставки и ремонта", "weight": 0.20, "desc": "Наличие на складе и минимальное время простоя авто"},
    {"id": "compatibility", "name": "Совместимость и безопасность", "weight": 0.15, "desc": "Точность соответствия OEM-стандартам и безопасность"},
]

ALTERNATIVES = [
    {"id": "A", "name": "A · Оригинальные детали (OEM)", "desc": "Заводские запчасти, максимальный ресурс, высокая цена"},
    {"id": "B", "name": "B · Проверенные аналоги (Aftermarket)", "desc": "Качественные бренды (TRW, Bosch, KYB), оптимальный баланс"},
    {"id": "C", "name": "C · Базовый ремонт (Бюджет / Восстановление)", "desc": "Минимальная стоимость, базовые комплектующие"},
]

EXPERTS = [
    "Дмитрий Волков (Старший механик)",
    "Руслан Алиев (Мастер-диагност)",
    "Алексей Ким (Мастер-приёмщик)",
]

DEFAULT_SCORES = {
    "A": {"cost": [5, 6, 5], "reliability": [10, 9, 10], "speed": [6, 5, 6], "compatibility": [10, 10, 9]},
    "B": {"cost": [8, 8, 9], "reliability": [8, 9, 8], "speed": [9, 8, 9], "compatibility": [8, 9, 8]},
    "C": {"cost": [10, 9, 10], "reliability": [5, 4, 5], "speed": [9, 9, 8], "compatibility": [6, 6, 7]},
}

WEIGHT_PRESETS = {
    "standard": {
        "name": "Стандарт СТО",
        "desc": "Сбалансированная оценка для типовых заказ-нарядов",
        "weights": {"cost": 0.30, "reliability": 0.35, "speed": 0.20, "compatibility": 0.15},
    },
    "safety": {
        "name": "Безопасность (тормоза/рулевое)",
        "desc": "Приоритет ресурса, OEM-совместимости и безопасности",
        "weights": {"cost": 0.10, "reliability": 0.45, "speed": 0.10, "compatibility": 0.35},
    },
    "urgent": {
        "name": "Срочный ремонт / такси",
        "desc": "Минимальный простой автомобиля и наличие на складе",
        "weights": {"cost": 0.25, "reliability": 0.20, "speed": 0.45, "compatibility": 0.10},
    },
    "economy": {
        "name": "Максимальная экономия",
        "desc": "Минимальный чек при приемлемой надёжности",
        "weights": {"cost": 0.50, "reliability": 0.20, "speed": 0.20, "compatibility": 0.10},
    },
}

BUDGET_LABELS = {
    "A": "A · Оригинальные детали",
    "B": "B · Проверенные аналоги",
    "C": "C · Базовый ремонт",
}

CRIT_ORDER = ["cost", "reliability", "speed", "compatibility"]
SAATY_RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12}


def _actor_tuple(actor: Optional[dict]) -> tuple[str, str]:
    if not actor:
        return ("system", "Система")
    return (str(actor.get("role", "system")), str(actor.get("display_name") or actor.get("name") or "Система"))


def get_rules_config() -> dict:
    init_db()
    cfg = dict(DEFAULT_RULES_CONFIG)
    with _get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM rules_config").fetchall()
    for r in rows:
        k = r["key"]
        if k in DEFAULT_RULES_CONFIG:
            default_val = DEFAULT_RULES_CONFIG[k]
            try:
                cfg[k] = int(round(float(r["value"]))) if isinstance(default_val, int) else float(r["value"])
            except Exception:
                cfg[k] = default_val
    return cfg


def update_rules_config(updates: dict, actor: Optional[dict] = None) -> dict:
    init_db()
    bounds = {
        "rule1_mileage": (0, 1000000, int),
        "rule3_work_cost": (0, 5000000, int),
        "rule4_score_diff": (0.0, 9.0, float),
        "rule6_high_score": (1.0, 10.0, float),
        "rule8_min_consensus": (0.0, 100.0, float),
    }
    with _get_conn() as conn:
        for k, v in updates.items():
            if k not in bounds or v is None:
                continue
            lo, hi, caster = bounds[k]
            val = caster(v)
            if not (lo <= val <= hi):
                raise ValueError(f"Значение для {k} должно быть в диапазоне {lo}–{hi} (получено {val})")
            conn.execute(
                "INSERT INTO rules_config (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, str(val)),
            )
        conn.commit()
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "rules_config_update", "rules_config", "global", updates)
    return get_rules_config()


def compute_ahp_weights(pairwise: dict) -> dict:
    """Метод анализа иерархий (МАИ / Саати) для 4 критериев."""
    n = len(CRIT_ORDER)
    matrix = [[1.0 for _ in range(n)] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            key = f"{CRIT_ORDER[i]}_{CRIT_ORDER[j]}"
            rev_key = f"{CRIT_ORDER[j]}_{CRIT_ORDER[i]}"
            if key in pairwise:
                val = float(pairwise[key])
            elif rev_key in pairwise:
                val = 1.0 / float(pairwise[rev_key])
            else:
                val = 1.0
            if val < (1.0 / 9.0) - 1e-6 or val > 9.0 + 1e-6:
                raise ValueError(f"Значение попарного сравнения '{key}' вне шкалы Саати (1/9..9): {val}")
            matrix[i][j] = val
            matrix[j][i] = 1.0 / val

    geo_means = []
    for i in range(n):
        prod = 1.0
        for j in range(n):
            prod *= matrix[i][j]
        geo_means.append(prod ** (1.0 / n))

    gm_sum = sum(geo_means)
    raw_weights = [g / gm_sum for g in geo_means]

    scaled = [w * 100.0 for w in raw_weights]
    floors = [int(math.floor(x)) for x in scaled]
    remainder = 100 - sum(floors)
    order = sorted(range(n), key=lambda idx: (scaled[idx] - floors[idx]), reverse=True)
    for k in range(remainder):
        floors[order[k]] += 1

    aw = [sum(matrix[i][j] * raw_weights[j] for j in range(n)) for i in range(n)]
    lambda_max = sum(aw[i] / raw_weights[i] for i in range(n)) / n
    ci = max(0.0, (lambda_max - n) / (n - 1))
    ri = SAATY_RI.get(n, 0.90)
    cr = (ci / ri) if ri > 0 else 0.0
    cr_pct = round(cr * 100.0, 2)

    return {
        "weights": {CRIT_ORDER[i]: round(raw_weights[i], 4) for i in range(n)},
        "weights_pct": {CRIT_ORDER[i]: floors[i] for i in range(n)},
        "matrix": [[round(matrix[i][j], 4) for j in range(n)] for i in range(n)],
        "lambda_max": round(lambda_max, 4),
        "ci": round(ci, 4),
        "ri": ri,
        "cr": round(cr, 4),
        "cr_pct": cr_pct,
        "is_consistent": cr < 0.10,
    }


def _check_oem_stock_shortage(context: dict) -> Optional[str]:
    """Check real pricelist warehouse stock for Rule 2 integration."""
    order_id = context.get("order_id")
    work_text = ""
    with _get_conn() as conn:
        if order_id:
            row = conn.execute("SELECT work_description FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row:
                work_text = str(row["work_description"] or "").lower()
        items = conn.execute("SELECT name, stock_a, stock_b FROM pricelist").fetchall()

    for it in items:
        if it["stock_a"] == 0 and it["stock_b"] > 0:
            if work_text:
                name_low = str(it["name"]).lower()
                if any(tok in name_low for tok in work_text.split() if len(tok) >= 5):
                    return f"На складе отсутствует OEM для «{it['name']}» (0 шт.), аналог B в наличии ({it['stock_b']} шт.)."
            else:
                return f"На складе закончились OEM-позиции (напр. «{it['name']}» — 0 шт., аналог B — {it['stock_b']} шт.)."
    return None


def apply_expert_rules(
    best_alt_id: str,
    scores_summary: dict,
    context: dict,
    consensus_index: float = 100.0,
    conflicts: Optional[list] = None,
    rules_config: Optional[dict] = None,
) -> list:
    """База знаний экспертной системы: продукционные правила ЕСЛИ-ТО."""
    cfg = rules_config if rules_config is not None else get_rules_config()
    r1_mileage = int(cfg["rule1_mileage"])
    r3_cost = int(cfg["rule3_work_cost"])
    r4_diff = float(cfg["rule4_score_diff"])
    r6_score = float(cfg["rule6_high_score"])
    r8_cons = float(cfg["rule8_min_consensus"])

    rules_triggered = []
    conflicts = conflicts or []
    mileage = context.get("mileage", 0)
    work_cost = context.get("work_cost", 0)
    urgency = context.get("urgency", "normal")
    budget_pref = context.get("budget_pref", "B")

    if mileage > r1_mileage and best_alt_id == "C":
        rules_triggered.append({
            "rule": f"ПРАВИЛО 1: ЕСЛИ пробег автомобиля > {r1_mileage:,} км И выбран вариант «C · Базовый ремонт», ТО рекомендовать переход на «B · Проверенные аналоги» для критических узлов.".replace(",", " "),
            "action": "Скорректирована рекомендация: при большом пробеге базовые детали имеют высокий риск повторного отказа.",
        })

    if best_alt_id == "A":
        shortage_note = _check_oem_stock_shortage(context)
        if urgency == "high" or shortage_note:
            action = shortage_note or "Рекомендовано предложить клиенту экспресс-установку проверенного аналога со склада без ожидания доставки."
            rules_triggered.append({
                "rule": "ПРАВИЛО 2: ЕСЛИ срочность ремонта высокая ИЛИ OEM-деталь отсутствует на складе И оптимален вариант «A · Оригинальные детали», ТО проверить наличие аналога B на локальном складе.",
                "action": action,
            })

    if work_cost >= r3_cost and best_alt_id == "A":
        rules_triggered.append({
            "rule": f"ПРАВИЛО 3: ЕСЛИ стоимость работ >= {r3_cost:,} ₸ И выбраны оригинальные детали, ТО предоставить клиенту расширенную гарантию СТО на 12 месяцев.".replace(",", " "),
            "action": "Активирована опция «Премиум-гарантия 1 год» при установке оригинальных запчастей.",
        })

    if budget_pref == "C" and scores_summary.get("B", 0) - scores_summary.get("C", 0) > r4_diff:
        rules_triggered.append({
            "rule": f"ПРАВИЛО 4: ЕСЛИ клиент запрашивает минимальный бюджет «C», НО экспертная оценка варианта «B» выше более чем на {r4_diff} балла, ТО аргументировать экономическую невыгодность дешёвых деталей.",
            "action": "Сформирована смета сравнения: переплата за аналог окупается за счёт вдвое большего ресурса.",
        })

    if best_alt_id == "B":
        rules_triggered.append({
            "rule": "ПРАВИЛО 5: ЕСЛИ победителем по взвешенной сумме стал вариант «B · Проверенные аналоги», ТО утвердить его как базовый стандарт заказа для оптимального соотношения цена/качество.",
            "action": "Вариант B рекомендован к утверждению в заказ-наряде.",
        })

    if scores_summary.get(best_alt_id, 0) >= r6_score:
        rules_triggered.append({
            "rule": f"ПРАВИЛО 6: ЕСЛИ итоговый взвешенный балл лучшей альтернативы >= {r6_score} из 10, ТО считать решение высоконадёжным и не требующим консилиума.",
            "action": "Высокая согласованность оценки: решение готово к немедленной передаче в цех.",
        })

    if consensus_index < r8_cons or len(conflicts) >= 2:
        rules_triggered.append({
            "rule": f"ПРАВИЛО 8: ЕСЛИ индекс согласованности экспертной комиссии < {r8_cons}% ИЛИ зафиксировано >= 2 спорных критериев (разброс >= 4 балла), ТО назначить очный консилиум перед согласованием сметы.",
            "action": f"Обнаружено расхождение мнений (согласованность {consensus_index}%, спорных ячеек: {len(conflicts)}). Проверьте подсвеченные оценки.",
        })

    if not rules_triggered:
        rules_triggered.append({
            "rule": "ПРАВИЛО 7 (Базовое): ЕСЛИ специальные ограничения не сработали, ТО принять решение строго по максимуму взвешенного экспертного балла.",
            "action": f"Утверждён вариант {best_alt_id} на основе расчёта весов.",
        })

    return rules_triggered


def _resolve_criteria(custom_weights: Optional[dict] = None) -> list[dict]:
    if not custom_weights:
        return [dict(c) for c in CRITERIA]
    req_ids = [c["id"] for c in CRITERIA]
    missing = [cid for cid in req_ids if cid not in custom_weights]
    if missing:
        raise ValueError(f"Отсутствуют веса для критериев: {', '.join(missing)}")
    vals = {}
    for cid in req_ids:
        w = custom_weights[cid]
        if not isinstance(w, (int, float)) or isinstance(w, bool) or not (0.0 <= w <= 1.0):
            raise ValueError(f"Некорректный вес для критерия '{cid}': {w} (ожидается 0.0–1.0)")
        vals[cid] = float(w)
    total = sum(vals.values())
    if not (0.99 <= total <= 1.01):
        raise ValueError(f"Сумма весов критериев должна быть 100% (получено {round(total * 100, 1)}%)")
    return [{**c, "weight": round(vals[c["id"]] / total, 4)} for c in CRITERIA]


def evaluate_alternatives(
    scores_data: dict,
    context: dict = None,
    save: bool = True,
    custom_weights: Optional[dict] = None,
    actor: Optional[dict] = None,
) -> dict:
    if context is None:
        context = {}

    effective_criteria = _resolve_criteria(custom_weights)
    results = []
    scores_summary = {}
    all_stds = []
    conflicts = []
    expert_count = len(EXPERTS)

    for alt in ALTERNATIVES:
        aid = alt["id"]
        alt_scores = scores_data.get(aid, {})
        weighted_total = 0.0
        criteria_breakdown = {}

        for crit in effective_criteria:
            cid = crit["id"]
            weight = crit["weight"]
            raw_scores = alt_scores.get(cid, [5, 5, 5])
            if not isinstance(raw_scores, list) or len(raw_scores) == 0:
                raise ValueError(f"Для альтернативы {aid} и критерия {cid} должен быть непустой список оценок.")
            exp_scores = []
            for s in raw_scores:
                if not isinstance(s, (int, float)) or isinstance(s, bool):
                    raise ValueError(f"Некорректное значение оценки: {s}")
                val = int(s) if float(s).is_integer() else float(s)
                if not (1 <= val <= 10):
                    raise ValueError(f"Оценка {val} для {aid}/{cid} вне допустимого диапазона 1–10.")
                exp_scores.append(val)

            expert_count = len(exp_scores)
            avg_score = sum(exp_scores) / len(exp_scores)
            variance = sum((x - avg_score) ** 2 for x in exp_scores) / len(exp_scores)
            std_dev = math.sqrt(variance)
            spread = max(exp_scores) - min(exp_scores)
            is_conflict = spread >= 4

            all_stds.append(std_dev)
            if is_conflict:
                conflicts.append({
                    "alt_id": aid, "alt_name": alt["name"],
                    "crit_id": cid, "crit_name": crit["name"],
                    "scores": exp_scores, "spread": spread,
                })

            weighted_val = avg_score * weight
            weighted_total += weighted_val
            criteria_breakdown[cid] = {
                "name": crit["name"],
                "weight": weight,
                "expert_scores": exp_scores,
                "avg": round(avg_score, 2),
                "weighted": round(weighted_val, 3),
                "std": round(std_dev, 2),
                "spread": spread,
                "conflict": is_conflict,
            }

        weighted_total = round(weighted_total, 2)
        scores_summary[aid] = weighted_total
        results.append({
            "id": aid,
            "name": alt["name"],
            "desc": alt["desc"],
            "total_score": weighted_total,
            "breakdown": criteria_breakdown,
        })

    results.sort(key=lambda x: x["total_score"], reverse=True)
    for idx, r in enumerate(results, 1):
        r["rank"] = idx

    best = results[0]
    second = results[1] if len(results) >= 2 else None
    margin = round(best["total_score"] - second["total_score"], 2) if second else 0.0
    is_tie = second is not None and best["total_score"] == second["total_score"]
    mean_std = (sum(all_stds) / len(all_stds)) if all_stds else 0.0
    consensus_index = round(max(0.0, 100.0 - (mean_std / 4.5) * 100.0), 1)

    if margin >= 1.0 and consensus_index >= 75.0:
        confidence_level = "Высокая"
    elif margin >= 0.4 and consensus_index >= 60.0:
        confidence_level = "Средняя"
    else:
        confidence_level = "Пограничная"

    rules_cfg = get_rules_config()
    triggered_rules = apply_expert_rules(
        best["id"], scores_summary, context,
        consensus_index=consensus_index, conflicts=conflicts, rules_config=rules_cfg,
    )

    recommended = best
    mileage = context.get("mileage", 0)
    r1_mileage = int(rules_cfg["rule1_mileage"])
    rule1_override = mileage > r1_mileage and best["id"] == "C"
    if rule1_override:
        alt_b = next((r for r in results if r["id"] == "B"), None)
        if alt_b:
            recommended = alt_b

    if rule1_override and recommended["id"] == "B":
        r1_fmt = f"{r1_mileage:,}".replace(",", " ")
        recommendation_text = (
            f"По взвешенной балльной оценке {expert_count} экспертов лидирует вариант "
            f"«{best['name']}» ({best['total_score']} / 10.0), однако сработало ПРАВИЛО 1 "
            f"(пробег {mileage} км > {r1_fmt} км). Итоговая рекомендация скорректирована на "
            f"«{recommended['name']}» ({recommended['total_score']} / 10.0) для снижения риска повторного отказа."
        )
    else:
        recommendation_text = (
            f"На основании взвешенной балльной оценки {expert_count} экспертов предпочтительным решением является "
            f"«{recommended['name']}» (итоговый балл: {recommended['total_score']} / 10.0). "
            f"Данный вариант лидирует по совокупности заданных весов критериев."
        )
        if is_tie and second:
            recommendation_text += (
                f" Внимание: зафиксировано равенство баллов с вариантом «{second['name']}» "
                f"({second['total_score']} / 10.0) — рекомендуется дополнительное согласование с клиентом."
            )

    created_at = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    eval_id = None

    if save:
        init_db()
        with _get_conn() as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO evaluations (
                    created_at, order_context, criteria_json, scores_json,
                    results_json, best_alternative, recommendation, triggered_rules_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                created_at,
                json.dumps(context, ensure_ascii=False),
                json.dumps(effective_criteria, ensure_ascii=False),
                json.dumps(scores_data, ensure_ascii=False),
                json.dumps(results, ensure_ascii=False),
                recommended["name"],
                recommendation_text,
                json.dumps(triggered_rules, ensure_ascii=False),
            ))
            eval_id = c.lastrowid
            conn.commit()
        ar, an = _actor_tuple(actor)
        log_audit(ar, an, "sppr_evaluate", "evaluation", eval_id, {"recommended": recommended["id"]})

    return {
        "eval_id": eval_id,
        "saved": save,
        "created_at": created_at,
        "criteria": effective_criteria,
        "results": results,
        "best": best,
        "recommended": recommended,
        "rule1_override": rule1_override and recommended["id"] == "B",
        "is_tie": is_tie,
        "margin": margin,
        "consensus_index": consensus_index,
        "confidence_level": confidence_level,
        "conflicts": conflicts,
        "recommendation": recommendation_text,
        "triggered_rules": triggered_rules,
    }


def _parse_eval_row(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "created_at": r["created_at"],
        "order_context": json.loads(r["order_context"]),
        "criteria": json.loads(r["criteria_json"]),
        "scores": json.loads(r["scores_json"]),
        "results": json.loads(r["results_json"]),
        "best_alternative": r["best_alternative"],
        "recommendation": r["recommendation"],
        "triggered_rules": json.loads(r["triggered_rules_json"]),
    }


def get_history(limit: int = 50, offset: int = 0, q: Optional[str] = None) -> list[dict]:
    init_db()
    lim = max(1, min(500, int(limit)))
    off = max(0, int(offset))
    where = ""
    params: list = []
    if q and q.strip():
        qv = q.strip()
        like = f"%{qv}%"
        like_no_hash = f"%{qv.lstrip('#')}%"
        where = " WHERE (CAST(id AS TEXT) LIKE ? OR order_context LIKE ? OR best_alternative LIKE ? OR recommendation LIKE ?)"
        params.extend([like_no_hash, like, like, like])
    params.extend([lim, off])
    with _get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM evaluations{where} ORDER BY id DESC LIMIT ? OFFSET ?",
            params,
        ).fetchall()
    return [_parse_eval_row(r) for r in rows]


def get_history_total() -> int:
    init_db()
    with _get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM evaluations").fetchone()[0]


def get_evaluation(eval_id: int) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
    return _parse_eval_row(row) if row else None


def delete_evaluation(eval_id: int, actor: Optional[dict] = None) -> bool:
    init_db()
    with _get_conn() as conn:
        conn.execute("UPDATE orders SET last_eval_id = NULL WHERE last_eval_id = ?", (eval_id,))
        cur = conn.execute("DELETE FROM evaluations WHERE id = ?", (eval_id,))
        conn.commit()
        ok = cur.rowcount > 0
    if ok:
        ar, an = _actor_tuple(actor)
        log_audit(ar, an, "sppr_delete", "evaluation", eval_id, {})
    return ok


def apply_evaluation_to_order(oid: int, eval_id: int, actor: Optional[dict] = None) -> Optional[dict]:
    init_db()
    with _get_conn() as conn:
        eval_row = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
        order_row = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if not eval_row or not order_row:
            return None
        best_alt = str(eval_row["best_alternative"] or "").strip()
        prefix = best_alt[:1] if best_alt[:1] in BUDGET_LABELS else "B"
        budget_label = BUDGET_LABELS[prefix]
        conn.execute(
            "UPDATE orders SET budget_level = ?, last_eval_id = ? WHERE id = ?",
            (budget_label, eval_id, oid),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        out = dict(updated)
    ar, an = _actor_tuple(actor)
    log_audit(ar, an, "sppr_apply", "order", oid, {"eval_id": eval_id, "budget_level": budget_label})
    return out
