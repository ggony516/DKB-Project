import hashlib
import hmac
import re
import secrets
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User

PBKDF2_ITERATIONS = 390_000


# ---------- 비밀번호 해시 (평문 저장 금지) ----------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
    return hmac.compare_digest(check, digest)


def is_strong_password(password: str) -> bool:
    return len(password) >= 8 and re.search(r"[A-Za-z]", password) and re.search(r"\d", password)


# ---------- 로그인 실패 제한 (무차별 대입 방지) ----------
MAX_FAILS = 5
LOCK_SECONDS = 600
_fails: dict[str, list[float]] = {}


def is_locked(username: str) -> bool:
    now = time.time()
    recent = [t for t in _fails.get(username, []) if now - t < LOCK_SECONDS]
    _fails[username] = recent
    return len(recent) >= MAX_FAILS


def record_fail(username: str) -> None:
    _fails.setdefault(username, []).append(time.time())


def clear_fails(username: str) -> None:
    _fails.pop(username, None)


# ---------- CSRF 토큰 ----------
def get_csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def check_csrf(request: Request, token: str) -> None:
    expected = request.session.get("csrf")
    if not expected or not token or not hmac.compare_digest(expected, token):
        raise HTTPException(status_code=403, detail="잘못된 요청입니다. 페이지를 새로고침 후 다시 시도하세요.")


# ---------- 현재 로그인 사용자 ----------
def get_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.get(User, user_id)


def require_user(user: User | None = Depends(get_current_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    return user
