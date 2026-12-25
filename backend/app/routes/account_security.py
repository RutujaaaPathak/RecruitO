"""Password-confirmed enrollment and single-use authenticator verification."""
import base64
import hashlib
import hmac
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, SecretStr
from sqlalchemy.orm import Session

from app import auth, models
from app.deps import get_db
from app.rate_limit import check_rate_limit, reset_rate_limit
from app.utils import verify_password

router = APIRouter(prefix="/settings/2fa", tags=["account security"])
member = auth.RoleChecker(["user", "company"])


def cipher(user_id):
    key = hmac.digest(auth.SECRET_KEY.encode(), f"recruito:totp:v1:{user_id}".encode(), "sha256")
    return Fernet(base64.urlsafe_b64encode(key))


def recovery_hash(value):
    return hashlib.sha256(value.strip().replace("-", "").upper().encode()).hexdigest()


def time_code(secret, step):
    return TOTP(secret, 6, hashes.SHA1(), 30).generate(step * 30).decode()


def version(user):
    return (getattr(user, "authenticator", None) or {}).get("version", "")


def consume(user, code, enrolling=False):
    """Caller holds the user row lock until the used code is committed."""
    check_rate_limit(f"totp:{user.id}", 6, 300, "Too many codes. Wait five minutes.")
    state = dict(user.authenticator)
    value = code.strip()
    if not enrolling:
        hashed = recovery_hash(value)
        for stored in state.get("recovery", []):
            if hmac.compare_digest(hashed, stored):
                state["recovery"] = [x for x in state["recovery"] if x != stored]
                user.authenticator = state
                reset_rate_limit(f"totp:{user.id}")
                return
    try:
        secret = cipher(user.id).decrypt(state["pending" if enrolling else "secret"].encode(),
                                         ttl=600 if enrolling else None)
    except (InvalidToken, KeyError):
        raise HTTPException(400, "Restart setup or use an unused recovery code.") from None
    now = int(time.time()) // 30
    if len(value) == 6 and value.isascii() and value.isdecimal():
        for step in (now, now - 1, now + 1):
            if step > state.get("last", -1) and hmac.compare_digest(time_code(secret, step), value):
                user.authenticator = {**state, "last": step}
                reset_rate_limit(f"totp:{user.id}")
                return
    raise HTTPException(400, "Invalid or already used code. Wait for a fresh code and retry.")


class Password(BaseModel):
    password: SecretStr


class Confirmation(Password):
    code: SecretStr


def recheck(db, user, payload, response):
    response.headers["Cache-Control"] = "no-store"
    prior = version(user)
    check_rate_limit(f"reauth:{user.id}", 10, 300, "Too many requests. Wait five minutes.")
    db.refresh(user, with_for_update=True)
    if user.deleted_at is not None or not user.is_active or prior != version(user):
        raise HTTPException(401, "Sign in again.")
    if not verify_password(payload.password.get_secret_value(), user.password):
        raise HTTPException(403, "Current password is incorrect.")
    return user.authenticator or {}


@router.post("/setup")
def setup(payload: Password, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    state = recheck(db, user, payload, response)
    if state.get("secret"):
        raise HTTPException(409, "Two-factor authentication is already enabled.")
    raw = secrets.token_bytes(20)
    user.authenticator = {"version": version(user), "pending": cipher(user.id).encrypt(raw).decode()}
    db.commit()
    return {"setup_key": base64.b32encode(raw).decode(), "email": user.email}


@router.post("/confirm")
def confirm(payload: Confirmation, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    state = recheck(db, user, payload, response)
    if not state.get("pending") or state.get("secret"):
        raise HTTPException(409, "Start authenticator setup first.")
    consume(user, payload.code.get_secret_value(), enrolling=True)
    codes = [secrets.token_hex(10).upper() for _ in range(8)]
    user.authenticator = {"version": secrets.token_hex(16), "secret": state["pending"],
                          "last": user.authenticator["last"],
                          "recovery": [recovery_hash(code) for code in codes]}
    db.commit()
    return {"recovery_codes": codes, **session(user)}


@router.post("/disable")
def disable(payload: Confirmation, response: Response, user=Depends(member), db: Session = Depends(get_db)):
    state = recheck(db, user, payload, response)
    if not state.get("secret"):
        raise HTTPException(409, "Two-factor authentication is already off.")
    consume(user, payload.code.get_secret_value())
    user.authenticator = {"version": secrets.token_hex(16)}
    db.commit()
    return session(user)


def session(user):
    role = user.role.value
    token = auth.create_access_token({"sub": user.email, "id": user.id, "role": role,
                                      "name": user.name, "sv": version(user)})
    return {"access_token": token, "token_type": "bearer", "role": role, "name": user.name}
