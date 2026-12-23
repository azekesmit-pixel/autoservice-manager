from contextlib import asynccontextmanager
import csv
import io
from pathlib import Path
import re
import subprocess
import sys
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

from expert_engine import (
    ALTERNATIVES,
    CRITERIA,
    DEFAULT_SCORES,
    EXPERTS,
    WEIGHT_PRESETS,
    apply_evaluation_to_order,
    authenticate_role,
    authenticate_user,
    build_report_email,
    change_admin_pin,
    change_own_password,
    clear_support_messages,
    compute_ahp_weights,
    confirm_password_reset,
    create_db_backup,
    create_master,
    create_order,
    create_password_reset_code,
    create_pricelist_item,
    create_user_account,
    delete_evaluation,
    delete_master,
    delete_order,
    delete_pricelist_item,
    evaluate_alternatives,
    generate_support_reply,
    get_ai_config,
    get_analytics,
    get_app_settings,
    get_evaluation,
    get_history,
    get_history_total,
    get_logger,
    get_rules_config,
    get_session,
    init_db,
    is_db_in_onedrive,
    list_audit_log,
    list_db_backups,
    list_email_outbox,
    list_masters,
    list_orders as db_list_orders,
    list_pricelist as db_list_pricelist,
    list_public_login_users,
    list_support_messages,
    list_users,
    logout_session,
    lookup_vehicle_history,
    register_user_account,
    restore_order,
    revoke_all_sessions,
    send_email_message,
    set_user_password,
    test_gemini_connection,
    update_ai_config,
    update_app_settings,
    update_master,
    update_order,
    update_order_status,
    update_own_profile,
    update_pricelist_item,
    update_rules_config,
    update_user_account,
)

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
SESSION_COOKIE = "autoservice_session"
logger = get_logger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("AutoService Manager API started (onedrive=%s)", is_db_in_onedrive())
    yield


app = FastAPI(title="AutoService Manager", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

OrderStatus = Literal[
    "Диагностика",
    "В работе",
    "Ожидает запчасти",
    "Готов к выдаче",
    "Выдан и оплачен",
    "Отменён",
]
PaymentMethod = Literal["Не оплачен", "Наличные", "Kaspi / Карта", "Безналичный расчёт"]
RoleId = Literal["admin", "reception", "mechanic"]
AltId = Literal["A", "B", "C"]
CritId = Literal["cost", "reliability", "speed", "compatibility"]

REQUIRED_ALTS = {"A", "B", "C"}
REQUIRED_CRITERIA = {"cost", "reliability", "speed", "compatibility"}


# ---------------- Auth & RBAC Helpers ----------------

def _extract_token(request: Request) -> Optional[str]:
    hdr = request.headers.get("X-Auth-Token", "").strip()
    if hdr:
        return hdr
    cookie = request.cookies.get(SESSION_COOKIE, "").strip()
    return cookie or None


def get_actor(request: Request) -> Optional[dict]:
    return get_session(_extract_token(request))


def require_auth(request: Request) -> dict:
    actor = get_actor(request)
    if not actor:
        raise HTTPException(status_code=401, detail="Требуется авторизация (выберите роль)")
    return actor


def require_perm(request: Request, perm: str) -> dict:
    actor = require_auth(request)
    if perm not in actor.get("perms", []):
        raise HTTPException(status_code=403, detail=f"Недостаточно прав (требуется: {perm})")
    return actor


def _csv_safe(val) -> str:
    s = str(val if val is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


# ---------------- Pydantic Models ----------------

class AuthSwitchRequest(BaseModel):
    role: RoleId
    pin: str = ""


class AuthLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = ""


class AuthRegisterRequest(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=4, max_length=64)
    confirm_password: str = Field(..., min_length=4, max_length=64)
    username: str = ""
    specialty: str = "Механик"
    phone: str = ""


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(None, min_length=2, max_length=120)
    email: Optional[str] = Field(None, max_length=160)
    phone: Optional[str] = Field(None, max_length=60)
    specialty: Optional[str] = Field(None, max_length=120)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    code: str = Field(..., min_length=4, max_length=16)
    new_password: str = Field(..., min_length=4, max_length=64)
    confirm_password: str = Field(..., min_length=4, max_length=64)


class SendEmailReportRequest(BaseModel):
    recipient: str = Field(..., min_length=5, max_length=160)
    report_type: Literal["order", "evaluation", "analytics"]
    entity_id: Optional[int] = None
    note: str = Field("", max_length=1000)


class PinChangeRequest(BaseModel):
    old_pin: str = Field(..., min_length=1)
    new_pin: str = Field(..., min_length=4, max_length=32)


class OwnPasswordChangeRequest(BaseModel):
    old_password: str = ""
    new_password: str = Field(..., min_length=4, max_length=64)


class AdminSetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=4, max_length=64)


class UserCreateRequest(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=120)
    role: RoleId = "mechanic"
    username: str = ""
    email: str = ""
    password: str = ""
    specialty: str = "Механик"
    phone: str = ""
    is_master: Optional[bool] = None


class UserUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(None, min_length=2, max_length=120)
    role: Optional[RoleId] = None
    email: Optional[str] = Field(None, max_length=160)
    active: Optional[bool] = None
    specialty: Optional[str] = None
    phone: Optional[str] = None
    is_master: Optional[bool] = None


class AppSettingsUpdate(BaseModel):
    company_name: Optional[str] = Field(None, max_length=120)
    company_city: Optional[str] = Field(None, max_length=80)
    company_address: Optional[str] = Field(None, max_length=200)
    company_phone: Optional[str] = Field(None, max_length=60)
    company_bin: Optional[str] = Field(None, max_length=60)
    work_hours: Optional[str] = Field(None, max_length=40)
    currency_symbol: Optional[str] = Field(None, max_length=8)
    hourly_rate: Optional[int] = Field(None, ge=0, le=1000000)
    default_warranty_days: Optional[int] = Field(None, ge=0, le=3650)
    print_footer: Optional[str] = Field(None, max_length=600)
    require_login: Optional[bool] = None
    session_timeout_hours: Optional[int] = Field(None, ge=1, le=720)
    default_page_size: Optional[int] = None
    auto_backup_keep: Optional[int] = Field(None, ge=1, le=50)
    smtp_host: Optional[str] = Field(None, max_length=160)
    smtp_port: Optional[int] = Field(None, ge=1, le=65535)
    smtp_user: Optional[str] = Field(None, max_length=160)
    smtp_password: Optional[str] = Field(None, max_length=200)
    smtp_from: Optional[str] = Field(None, max_length=160)
    smtp_use_tls: Optional[bool] = None


class OrderItemModel(BaseModel):
    item_type: Literal["work", "part"]
    description: str = Field(..., min_length=1)
    qty: float = Field(1.0, gt=0, le=10000)
    unit_price: int = Field(0, ge=0)
    sku: str = ""


def _validate_phone(v: str) -> str:
    s = v.strip()
    digits = re.sub(r"\D", "", s)
    if len(digits) < 7:
        raise ValueError("Телефон должен содержать минимум 7 цифр")
    return s


def _validate_vin(v: str) -> str:
    s = v.strip().upper()
    if len(s) < 6 or len(s) > 17 or not re.fullmatch(r"[A-Z0-9]+", s):
        raise ValueError("VIN должен содержать от 6 до 17 латинских букв/цифр")
    if len(s) == 17 and any(ch in s for ch in ("I", "O", "Q")):
        raise ValueError("17-значный VIN не должен содержать символы I, O, Q")
    return s


class OrderCreate(BaseModel):
    client: str = Field(..., min_length=1)
    phone: str = Field(..., min_length=1)
    car: str = Field(..., min_length=1)
    plate: str = Field(..., min_length=1)
    vin: str = Field(..., min_length=1)
    mileage: int = Field(..., ge=0)
    master: str = Field(..., min_length=1)
    budget_level: str = Field(..., min_length=1)
    work_description: str = Field(..., min_length=1)
    work_cost: int = Field(0, ge=0)
    parts_description: str = ""
    parts_cost: int = Field(0, ge=0)
    deadline: str = "—"
    payment_method: PaymentMethod = "Не оплачен"
    paid_amount: int = Field(0, ge=0)
    discount_pct: float = Field(0.0, ge=0.0, le=100.0)
    items: Optional[list[OrderItemModel]] = None

    @field_validator("client", "car", "plate", "master", "budget_level", "work_description")
    @classmethod
    def strip_required(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Поле не может быть пустым")
        return s

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("vin")
    @classmethod
    def check_vin(cls, v: str) -> str:
        return _validate_vin(v)


class OrderUpdate(BaseModel):
    client: Optional[str] = Field(None, min_length=1)
    phone: Optional[str] = Field(None, min_length=1)
    car: Optional[str] = Field(None, min_length=1)
    plate: Optional[str] = Field(None, min_length=1)
    vin: Optional[str] = Field(None, min_length=1)
    mileage: Optional[int] = Field(None, ge=0)
    master: Optional[str] = Field(None, min_length=1)
    budget_level: Optional[str] = Field(None, min_length=1)
    status: Optional[OrderStatus] = None
    work_description: Optional[str] = Field(None, min_length=1)
    work_cost: Optional[int] = Field(None, ge=0)
    parts_description: Optional[str] = None
    parts_cost: Optional[int] = Field(None, ge=0)
    deadline: Optional[str] = None
    payment_method: Optional[PaymentMethod] = None
    paid_amount: Optional[int] = Field(None, ge=0)
    discount_pct: Optional[float] = Field(None, ge=0.0, le=100.0)
    items: Optional[list[OrderItemModel]] = None

    @field_validator("client", "car", "plate", "master", "budget_level", "work_description")
    @classmethod
    def strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Поле не может быть пустым")
        return s

    @field_validator("phone")
    @classmethod
    def check_opt_phone(cls, v: Optional[str]) -> Optional[str]:
        return _validate_phone(v) if v is not None else None

    @field_validator("vin")
    @classmethod
    def check_opt_vin(cls, v: Optional[str]) -> Optional[str]:
        return _validate_vin(v) if v is not None else None


class StatusChange(BaseModel):
    status: OrderStatus


class MasterCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    specialty: str = "Механик"
    phone: str = ""


class PricelistCreate(BaseModel):
    category: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    work_cost: int = Field(0, ge=0)
    part_a_cost: int = Field(0, ge=0)
    part_b_cost: int = Field(0, ge=0)
    part_c_cost: int = Field(0, ge=0)
    duration: str = "—"
    parts_hint: str = ""
    stock_a: int = Field(2, ge=0)
    stock_b: int = Field(6, ge=0)
    stock_c: int = Field(8, ge=0)

    @field_validator("category", "name")
    @classmethod
    def strip_req(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Поле не может быть пустым")
        return s


class PricelistUpdate(BaseModel):
    category: Optional[str] = Field(None, min_length=1)
    name: Optional[str] = Field(None, min_length=1)
    work_cost: Optional[int] = Field(None, ge=0)
    part_a_cost: Optional[int] = Field(None, ge=0)
    part_b_cost: Optional[int] = Field(None, ge=0)
    part_c_cost: Optional[int] = Field(None, ge=0)
    duration: Optional[str] = None
    parts_hint: Optional[str] = None
    stock_a: Optional[int] = Field(None, ge=0)
    stock_b: Optional[int] = Field(None, ge=0)
    stock_c: Optional[int] = Field(None, ge=0)


class ExpertContext(BaseModel):
    mileage: int = Field(0, ge=0)
    work_cost: int = Field(0, ge=0)
    urgency: Literal["normal", "high"] = "normal"
    budget_pref: AltId = "B"
    order_id: Optional[int] = None
    order_label: Optional[str] = None


class ExpertEvaluateRequest(BaseModel):
    scores: dict[AltId, dict[CritId, list[int]]]
    context: ExpertContext = Field(default_factory=ExpertContext)
    weights: Optional[dict[CritId, float]] = None

    @field_validator("scores")
    @classmethod
    def validate_scores(cls, v: dict[AltId, dict[CritId, list[int]]]):
        missing_alts = REQUIRED_ALTS - set(v.keys())
        if missing_alts:
            raise ValueError(f"Отсутствуют альтернативы: {', '.join(sorted(missing_alts))}")
        expected_experts = len(EXPERTS)
        for aid, crit_map in v.items():
            missing_crit = REQUIRED_CRITERIA - set(crit_map.keys())
            if missing_crit:
                raise ValueError(f"Для альтернативы {aid} отсутствуют критерии: {', '.join(sorted(missing_crit))}")
            for cid, values in crit_map.items():
                if len(values) != expected_experts:
                    raise ValueError(
                        f"Для {aid}/{cid} ожидается ровно {expected_experts} оценок экспертов, получено {len(values)}"
                    )
                for score in values:
                    if not (1 <= score <= 10):
                        raise ValueError(f"Оценка {score} для {aid}/{cid} должна быть в диапазоне от 1 до 10")
        return v

    @field_validator("weights")
    @classmethod
    def validate_weights(cls, v: Optional[dict[CritId, float]]):
        if v is None:
            return None
        missing = REQUIRED_CRITERIA - set(v.keys())
        if missing:
            raise ValueError(f"Отсутствуют веса для критериев: {', '.join(sorted(missing))}")
        for cid, w in v.items():
            if not (0.0 <= w <= 1.0):
                raise ValueError(f"Вес критерия '{cid}' должен быть от 0 до 1 (получено {w})")
        total = sum(v.values())
        if not (0.99 <= total <= 1.01):
            raise ValueError(f"Сумма весов должна быть равна 100% (получено {round(total * 100, 1)}%)")
        return v


class AhpRequest(BaseModel):
    pairwise: dict[str, float]

    @field_validator("pairwise")
    @classmethod
    def validate_pairwise(cls, v: dict[str, float]):
        for key, val in v.items():
            if val < (1.0 / 9.0) - 1e-6 or val > 9.0 + 1e-6:
                raise ValueError(f"Значение '{key}' должно быть в диапазоне шкалы Саати (1/9..9)")
        return v


class RulesConfigUpdate(BaseModel):
    rule1_mileage: Optional[int] = Field(None, ge=0, le=1000000)
    rule3_work_cost: Optional[int] = Field(None, ge=0, le=5000000)
    rule4_score_diff: Optional[float] = Field(None, ge=0.0, le=9.0)
    rule6_high_score: Optional[float] = Field(None, ge=1.0, le=10.0)
    rule8_min_consensus: Optional[float] = Field(None, ge=0.0, le=100.0)


class SupportChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    role: Optional[str] = None

    @field_validator("message")
    @classmethod
    def strip_msg(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Сообщение не может быть пустым")
        return s


class AiConfigUpdate(BaseModel):
    api_key: Optional[str] = None
    clear_key: bool = False
    model: Optional[str] = Field(None, min_length=1, max_length=100)
    temperature: Optional[float] = Field(None, ge=0.0, le=1.5)
    system_note: Optional[str] = Field(None, max_length=1000)


class AiTestRequest(BaseModel):
    api_key: Optional[str] = None
    model: Optional[str] = None


# ---------------- Pages ----------------

@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    return templates.TemplateResponse(request, "index.html")


# ---------------- Auth API ----------------

@app.get("/api/auth/me")
def api_auth_me(request: Request):
    actor = get_actor(request)
    if not actor:
        return {"authenticated": False, "role": None, "display_name": "", "avatar": "", "username": "", "perms": []}
    return {"authenticated": True, **{k: v for k, v in actor.items() if k != "token"}}


@app.get("/api/auth/users")
def api_auth_users():
    return {
        "users": list_public_login_users(),
        "require_login": bool(get_app_settings().get("require_login", False)),
    }


@app.post("/api/auth/login")
def api_auth_login(payload: AuthLoginRequest):
    try:
        sess = authenticate_user(payload.username, payload.password)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    resp = JSONResponse(content={"authenticated": True, **sess})
    resp.set_cookie(
        key=SESSION_COOKIE,
        value=sess["token"],
        httponly=True,
        samesite="lax",
    )
    return resp


@app.post("/api/auth/logout")
def api_auth_logout(request: Request):
    logout_session(_extract_token(request))
    resp = JSONResponse(content={"ok": True})
    resp.delete_cookie(key=SESSION_COOKIE)
    return resp


@app.post("/api/auth/register", status_code=201)
def api_auth_register(payload: AuthRegisterRequest):
    try:
        sess = register_user_account(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    resp = JSONResponse(status_code=201, content={"authenticated": True, **sess})
    resp.set_cookie(
        key=SESSION_COOKIE,
        value=sess["token"],
        httponly=True,
        samesite="lax",
    )
    return resp


@app.put("/api/auth/profile")
def api_update_own_profile(payload: ProfileUpdateRequest, request: Request):
    actor = require_auth(request)
    try:
        updated = update_own_profile(actor["user_id"], payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Пользователь не найден"})
    return updated


@app.post("/api/auth/forgot-password")
def api_forgot_password(payload: ForgotPasswordRequest):
    try:
        reset_info = create_password_reset_code(payload.email)
        subject = "AutoService Manager — Код восстановления пароля"
        body = (
            f"Здравствуйте, {reset_info['display_name']}!\n\n"
            f"Ваш 6-значный код восстановления пароля: {reset_info['code']}\n"
            f"Логин учётной записи: {reset_info['username']}\n"
            f"Код действителен до: {reset_info['expires_at'].replace('T', ' ')}\n\n"
            "Если вы не запрашивали сброс пароля, проигнорируйте это письмо."
        )
        mail_res = send_email_message(
            recipient=reset_info["email"],
            subject=subject,
            body_text=body,
            report_type="password_reset",
            actor={"role": "system", "display_name": reset_info["display_name"]},
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    result = {
        "ok": True,
        "delivery_mode": mail_res["delivery_mode"],
        "message": (
            "Код восстановления отправлен на вашу электронную почту."
            if mail_res["delivery_mode"] == "smtp"
            else "SMTP не настроен — письмо сохранено локально в logs/outbox/."
        ),
    }
    if mail_res["delivery_mode"] == "local_outbox":
        result["demo_code"] = reset_info["code"]
    return result


@app.post("/api/auth/reset-password")
def api_reset_password(payload: ResetPasswordRequest):
    try:
        ok = confirm_password_reset(
            payload.email,
            payload.code,
            payload.new_password,
            payload.confirm_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=401, detail="Неверный или просроченный код восстановления")
    return {"ok": True}


@app.post("/api/auth/switch")
def api_auth_switch(payload: AuthSwitchRequest):
    try:
        sess = authenticate_role(payload.role, payload.pin)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    resp = JSONResponse(content={"authenticated": True, **sess})
    resp.set_cookie(
        key=SESSION_COOKIE,
        value=sess["token"],
        httponly=True,
        samesite="lax",
    )
    return resp


@app.put("/api/auth/pin")
def api_change_pin(payload: PinChangeRequest, request: Request):
    require_perm(request, "auth:pin")
    try:
        ok = change_admin_pin(payload.old_pin, payload.new_pin)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=401, detail="Неверный текущий PIN-код")
    return {"ok": True}


@app.put("/api/auth/password")
def api_change_own_password(payload: OwnPasswordChangeRequest, request: Request):
    actor = require_auth(request)
    try:
        ok = change_own_password(actor["user_id"], payload.old_password, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=401, detail="Неверный текущий пароль")
    return {"ok": True}


@app.post("/api/auth/revoke-all")
def api_revoke_all_sessions(request: Request):
    actor = require_perm(request, "users:write")
    revoked = revoke_all_sessions(except_token=_extract_token(request), actor=actor)
    return {"ok": True, "revoked": revoked}


# ---------------- Users & Settings API ----------------

@app.get("/api/users")
def api_list_users(request: Request, include_inactive: bool = True):
    require_perm(request, "users:write")
    return list_users(include_inactive=include_inactive)


@app.post("/api/users", status_code=201)
def api_create_user(payload: UserCreateRequest, request: Request):
    actor = require_perm(request, "users:write")
    try:
        return create_user_account(payload.model_dump(), actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.put("/api/users/{uid}")
def api_update_user(uid: int, payload: UserUpdateRequest, request: Request):
    actor = require_perm(request, "users:write")
    try:
        updated = update_user_account(uid, payload.model_dump(exclude_none=True), actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Пользователь не найден"})
    return updated


@app.put("/api/users/{uid}/password")
def api_admin_set_password(uid: int, payload: AdminSetPasswordRequest, request: Request):
    actor = require_perm(request, "users:write")
    keep_token = _extract_token(request) if actor.get("user_id") == uid else None
    try:
        ok = set_user_password(uid, payload.new_password, actor=actor, except_token=keep_token)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        return JSONResponse(status_code=404, content={"detail": "Пользователь не найден"})
    return {"ok": True}


@app.get("/api/settings")
def api_get_settings():
    return get_app_settings(mask_secrets=True)


@app.put("/api/settings")
def api_update_settings(payload: AppSettingsUpdate, request: Request):
    actor = require_perm(request, "settings:write")
    try:
        return update_app_settings(payload.model_dump(exclude_none=True), actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# ---------------- Email Reports API ----------------

@app.post("/api/email/send-report")
def api_send_email_report(payload: SendEmailReportRequest, request: Request):
    actor = require_auth(request)
    try:
        subject, body = build_report_email(payload.report_type, payload.entity_id, payload.note)
        res = send_email_message(
            recipient=payload.recipient,
            subject=subject,
            body_text=body,
            report_type=payload.report_type,
            actor=actor,
        )
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/email/outbox")
def api_email_outbox(request: Request, limit: int = Query(30, ge=1, le=200)):
    require_auth(request)
    return list_email_outbox(limit=limit)


# ---------------- Orders API (Sync = non-blocking threadpool) ----------------

@app.get("/api/orders")
def api_list_orders(
    request: Request,
    q: Optional[str] = None,
    status: Optional[str] = None,
    master: Optional[str] = None,
    sort_by: str = "id",
    sort_dir: str = "desc",
    page: Optional[int] = Query(None, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    include_deleted: bool = False,
):
    if include_deleted:
        require_perm(request, "orders:restore")
    return db_list_orders(
        q=q,
        status=status,
        master=master,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
        include_deleted=include_deleted,
    )


@app.get("/api/vehicles/lookup")
def api_lookup_vehicle(q: str = ""):
    return lookup_vehicle_history(q)


@app.post("/api/orders", status_code=201)
def api_add_order(data: OrderCreate, request: Request):
    actor = require_perm(request, "orders:write")
    return create_order(data.model_dump(), actor=actor)


@app.put("/api/orders/{oid}")
def api_edit_order(oid: int, data: OrderUpdate, request: Request):
    actor = require_perm(request, "orders:write")
    updated = update_order(oid, data.model_dump(exclude_none=True), actor=actor)
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Заказ-наряд не найден"})
    return updated


@app.patch("/api/orders/{oid}/status")
def api_set_status(oid: int, data: StatusChange, request: Request):
    actor = require_perm(request, "orders:status")
    updated = update_order_status(oid, data.status, actor=actor)
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Заказ-наряд не найден"})
    return updated


@app.delete("/api/orders/{oid}")
def api_remove_order(oid: int, request: Request):
    actor = require_perm(request, "orders:delete")
    if not delete_order(oid, actor=actor):
        return JSONResponse(status_code=404, content={"detail": "Заказ-наряд не найден"})
    return {"ok": True}


@app.post("/api/orders/{oid}/restore")
def api_restore_order(oid: int, request: Request):
    actor = require_perm(request, "orders:restore")
    restored = restore_order(oid, actor=actor)
    if restored is None:
        return JSONResponse(status_code=404, content={"detail": "Заказ-наряд не найден"})
    return restored


@app.post("/api/orders/{oid}/apply-evaluation/{eval_id}")
def api_apply_eval(oid: int, eval_id: int, request: Request):
    actor = require_perm(request, "sppr:evaluate")
    updated = apply_evaluation_to_order(oid, eval_id, actor=actor)
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Заказ-наряд или запись оценки не найдены"})
    return updated


# ---------------- Masters API ----------------

@app.get("/api/masters")
def api_list_masters(active_only: bool = True):
    return list_masters(active_only=active_only)


@app.post("/api/masters", status_code=201)
def api_add_master(data: MasterCreate, request: Request):
    actor = require_perm(request, "masters:write")
    return create_master(data.model_dump(), actor=actor)


@app.delete("/api/masters/{mid}")
def api_remove_master(mid: int, request: Request):
    actor = require_perm(request, "masters:write")
    if not delete_master(mid, actor=actor):
        return JSONResponse(status_code=404, content={"detail": "Мастер не найден"})
    return {"ok": True}


# ---------------- Analytics, Audit & Backups ----------------

@app.get("/api/analytics")
def api_analytics(period: Literal["today", "week", "month", "all"] = "all"):
    return get_analytics(period=period)


@app.get("/api/audit")
def api_audit_log(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    q: Optional[str] = None,
    action: Optional[str] = None,
):
    require_perm(request, "audit:read")
    return list_audit_log(limit=limit, q=q, action=action)


@app.get("/api/backups")
def api_list_backups(request: Request):
    require_perm(request, "backup:write")
    return {"backups": list_db_backups(), "in_onedrive": is_db_in_onedrive()}


@app.post("/api/backups", status_code=201)
def api_create_backup(request: Request):
    require_perm(request, "backup:write")
    keep = int(get_app_settings().get("auto_backup_keep", 10) or 10)
    return create_db_backup(keep_last=keep)


# ---------------- Pricelist API ----------------

@app.get("/api/pricelist")
def api_list_pricelist():
    return db_list_pricelist()


@app.post("/api/pricelist", status_code=201)
def api_add_pricelist_item(data: PricelistCreate, request: Request):
    actor = require_perm(request, "pricelist:write")
    return create_pricelist_item(data.model_dump(), actor=actor)


@app.put("/api/pricelist/{item_id}")
def api_edit_pricelist_item(item_id: int, data: PricelistUpdate, request: Request):
    actor = require_perm(request, "pricelist:write")
    updated = update_pricelist_item(item_id, data.model_dump(exclude_none=True), actor=actor)
    if updated is None:
        return JSONResponse(status_code=404, content={"detail": "Позиция прайс-листа не найдена"})
    return updated


@app.delete("/api/pricelist/{item_id}")
def api_remove_pricelist_item(item_id: int, request: Request):
    actor = require_perm(request, "pricelist:write")
    if not delete_pricelist_item(item_id, actor=actor):
        return JSONResponse(status_code=404, content={"detail": "Позиция прайс-листа не найдена"})
    return {"ok": True}


# ---------------- Expert System API ----------------

@app.get("/api/expert/meta")
def expert_meta():
    return {
        "criteria": CRITERIA,
        "alternatives": ALTERNATIVES,
        "experts": EXPERTS,
        "presets": WEIGHT_PRESETS,
        "default_scores": DEFAULT_SCORES,
        "rules_config": get_rules_config(),
    }


@app.post("/api/expert/ahp")
def api_ahp(payload: AhpRequest):
    try:
        return compute_ahp_weights(payload.pairwise)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/api/expert/rules-config")
def api_get_rules_config():
    return get_rules_config()


@app.put("/api/expert/rules-config")
def api_update_rules_config(payload: RulesConfigUpdate, request: Request):
    actor = require_perm(request, "sppr:config")
    try:
        return update_rules_config(payload.model_dump(exclude_none=True), actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/expert/evaluate")
def api_evaluate(payload: ExpertEvaluateRequest, request: Request):
    actor = require_perm(request, "sppr:evaluate")
    try:
        return evaluate_alternatives(
            payload.scores,
            payload.context.model_dump(exclude_none=True),
            save=True,
            custom_weights=payload.weights,
            actor=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/api/expert/history")
def api_history(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: Optional[str] = None,
):
    return get_history(limit=limit, offset=offset, q=q)


@app.get("/api/expert/history/count")
def api_history_count():
    return {"total": get_history_total()}


@app.get("/api/expert/history.csv")
def api_history_csv():
    rows = get_history(limit=500, offset=0)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["ID", "Дата", "Контекст", "Рекомендация", "Правила"])
    for item in rows:
        ctx = item.get("order_context") or {}
        ctx_parts = []
        if ctx.get("order_label"):
            ctx_parts.append(str(ctx["order_label"]))
        if "mileage" in ctx:
            ctx_parts.append(f"{ctx['mileage']} км")
        if "work_cost" in ctx:
            ctx_parts.append(f"{ctx['work_cost']} ₸")
        if ctx.get("urgency") == "high":
            ctx_parts.append("срочно")
        rules = " · ".join(
            str(r.get("rule", "")).split(":")[0].strip()
            for r in (item.get("triggered_rules") or [])
        )
        writer.writerow([
            _csv_safe(item["id"]),
            _csv_safe(item["created_at"]),
            _csv_safe(" | ".join(ctx_parts)),
            _csv_safe(item["best_alternative"]),
            _csv_safe(rules),
        ])
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="expert_history.csv"'},
    )


@app.get("/api/expert/history/{eval_id}")
def api_history_item(eval_id: int):
    item = get_evaluation(eval_id)
    if item is None:
        return JSONResponse(status_code=404, content={"detail": "Запись оценки не найдена"})
    return item


@app.delete("/api/expert/history/{eval_id}")
def api_delete_history_item(eval_id: int, request: Request):
    actor = require_perm(request, "sppr:delete")
    if not delete_evaluation(eval_id, actor=actor):
        return JSONResponse(status_code=404, content={"detail": "Запись оценки не найдена"})
    return {"ok": True}


@app.post("/api/expert/launch-desktop")
def launch_desktop():
    script_path = BASE_DIR / "expert_pyside6.py"
    if not script_path.exists():
        return JSONResponse(status_code=500, content={"detail": "Файл expert_pyside6.py не найден"})
    try:
        subprocess.Popen([sys.executable, str(script_path)])
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": f"Не удалось запустить PySide6: {exc}"})
    return {"status": "launched", "module": "expert_pyside6.py"}


# ---------------- AI Support Assistant API (per-role scope) ----------------

@app.get("/api/support/messages")
def api_list_support_messages(request: Request, scope: Optional[str] = None):
    actor = get_actor(request)
    eff_scope = scope or (actor["role"] if actor else "reception")
    return list_support_messages(scope=eff_scope)


@app.post("/api/support/chat")
def api_support_chat(payload: SupportChatRequest, request: Request):
    actor = get_actor(request)
    role = actor["role"] if actor else (payload.role or "reception")
    try:
        return generate_support_reply(payload.message, current_role=role, scope=role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.delete("/api/support/messages")
def api_clear_support_messages(request: Request, scope: Optional[str] = None):
    actor = get_actor(request)
    eff_scope = scope or (actor["role"] if actor else "reception")
    clear_support_messages(scope=eff_scope)
    return {"ok": True}


@app.get("/api/support/config")
def api_get_ai_config():
    return get_ai_config(mask_key=True)


@app.put("/api/support/config")
def api_update_ai_config(payload: AiConfigUpdate, request: Request):
    require_perm(request, "sppr:config")
    try:
        return update_ai_config(payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/support/test")
def api_test_ai_connection(payload: AiTestRequest, request: Request):
    require_perm(request, "sppr:config")
    return test_gemini_connection(payload.api_key, payload.model)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
