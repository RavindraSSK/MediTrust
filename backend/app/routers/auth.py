"""Registration, login (JWT), profile and password flows."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..email_service import send_reset_code_email
from ..models import AccessSession, User, audit
from ..otp_service import otp_store
from ..password_utils import hash_password, validate_password_for_bcrypt, verify_password
from ..rate_limit import LoginRateLimiter
from ..schemas import (
    AuthOut,
    ChangePasswordIn,
    ForgotPasswordIn,
    GenericMessageOut,
    LoginIn,
    LoginOut,
    RegisterIn,
    ResetPasswordIn,
    UserOut,
    VerifyResetCodeIn,
    VerifyResetCodeOut,
)
from ..security import ROLE_DOCTOR, ROLE_NURSE, create_access_token, get_current_user, revoke_sessions
from ..serializers import compose_full_name, serialize_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Auth"])

login_rate_limiter = LoginRateLimiter(
    max_attempts=settings.login_max_attempts, window_seconds=settings.login_window_seconds
)


def normalize_role(role: str | None) -> str:
    cleaned = (role or "").strip().lower()
    return {"doctor": "Doctor", "nurse": "Nurse", "admin": "Admin", "patient": "Patient"}.get(
        cleaned, (role or "").strip()
    )


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=AuthOut)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        return {"ok": False, "message": "Email already registered."}

    requested_role = normalize_role(data.role or "Doctor")
    if requested_role not in {ROLE_DOCTOR, ROLE_NURSE}:
        return {"ok": False, "message": "Unsupported role selected."}

    password, password_error = validate_password_for_bcrypt(data.password)
    if password_error:
        return {"ok": False, "message": password_error}

    user = User(
        full_name=compose_full_name(data.first_name, data.last_name),
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        password_hash=hash_password(password),
        role=requested_role,
        role_status="pending",
        hospital_name=(data.hospital_name or "").strip() or None,
    )
    db.add(user)
    db.flush()
    audit(db, "Registration", user.id)
    db.commit()
    return {"ok": True, "message": "Account created. An admin must approve this role before login."}


@router.post("/login", response_model=LoginOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = data.email.lower().strip()
    rate_limit_key = f"{email}|{get_client_ip(request)}"

    retry_after = login_rate_limiter.seconds_until_unblocked(rate_limit_key)
    if retry_after:
        return JSONResponse(
            status_code=429,
            content={
                "ok": False,
                "message": f"Too many failed login attempts. Please try again in {retry_after} seconds.",
            },
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(data.password, user.password_hash):
        login_rate_limiter.register_failure(rate_limit_key)
        logger.info("Failed login", extra={"event": "login_failed"})
        return {"ok": False, "message": "Invalid email or password."}

    login_rate_limiter.reset(rate_limit_key)

    role_status = (user.role_status or "").lower()
    if role_status != "approved":
        return {
            "ok": False,
            "message": (
                "Your role request is pending admin approval."
                if role_status == "pending"
                else "Your role request was rejected."
            ),
        }

    user.last_login_at = datetime.now(UTC)
    token, expires_in = create_access_token(user, db)
    audit(db, "Login", user.id)
    db.commit()
    profile = serialize_user(user)
    logger.info("Login for %s (%s)", user.id, user.role, extra={"event": "login", "user": user.id})
    return {
        "ok": True,
        "message": "Login successful.",
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": profile,
        "id": user.id,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": compose_full_name(user.first_name, user.last_name),
        "role": user.role,
        "role_status": role_status,
    }


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)


@router.post("/logout", response_model=GenericMessageOut)
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(AccessSession).filter_by(session_id=request.state.session_id, user_id=user.id).delete()
    audit(db, "Logout", user.id)
    db.commit()
    return {"ok": True, "message": "Signed out."}


reset_limiter = LoginRateLimiter(max_attempts=30, window_seconds=600)


def _allow_recovery(request: Request, action: str) -> bool:
    ip = request.client.host if request.client else "unknown"
    key = f"{action}:{ip}"
    if reset_limiter.seconds_until_unblocked(key):
        return False
    reset_limiter.register_failure(key)
    return True


@router.post("/request-reset", response_model=GenericMessageOut)
def request_reset(data: ForgotPasswordIn, request: Request, background: BackgroundTasks):
    if _allow_recovery(request, "request"):
        background.add_task(otp_store.deliver, data.email.lower().strip(), send_reset_code_email)
    return {"ok": True, "message": "If the account is eligible, a reset code will be emailed shortly."}


@router.post("/verify-reset-code", response_model=VerifyResetCodeOut)
def verify_reset_code(data: VerifyResetCodeIn, request: Request, db: Session = Depends(get_db)):
    invalid = {"ok": False, "message": "Invalid or expired reset code."}
    if not _allow_recovery(request, "verify"):
        return invalid
    user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    token = otp_store.verify(db, user, data.code) if user else None
    if not token:
        return invalid
    return JSONResponse(
        content={"ok": True, "message": "Reset code verified.", "reset_token": token},
        headers={"Cache-Control": "no-store"},
    )


@router.post("/reset-password", response_model=GenericMessageOut)
def reset_password(data: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    invalid = {"ok": False, "message": "Invalid or expired reset token."}
    if not _allow_recovery(request, "reset"):
        return invalid
    password, password_error = validate_password_for_bcrypt(data.new_password)
    if password_error:
        return {"ok": False, "message": password_error}

    user = db.query(User).filter(User.email == data.email.lower().strip()).with_for_update().first()
    if not user or not otp_store.consume(db, user, data.reset_token):
        return invalid
    user.password_hash = hash_password(password)
    revoke_sessions(db, user.id)
    audit(db, "Password reset", user.id)
    db.commit()
    return {"ok": True, "message": "Password reset successfully."}


@router.post("/change-password", response_model=GenericMessageOut)
def change_password(
    data: ChangePasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if data.email and data.email.lower().strip() != user.email:
        return {"ok": False, "message": "You can only change the password of the signed-in account."}

    if not verify_password(data.current_password, user.password_hash):
        return {"ok": False, "message": "Current password is incorrect."}

    new_password, password_error = validate_password_for_bcrypt(data.new_password)
    if password_error:
        return {"ok": False, "message": password_error}

    user.password_hash = hash_password(new_password)
    revoke_sessions(db, user.id)
    audit(db, "Password change", user.id)
    db.commit()
    return {"ok": True, "message": "Password changed successfully."}
