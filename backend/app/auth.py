"""Xodimlar autentifikatsiyasi: parol xeshi, sessiya tokenlari, login urinishlarini cheklash."""

import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import StaffRole, StaffSession, StaffUser

_ITER = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITER).hex()
    return f"pbkdf2_sha256${_ITER}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iters)).hex()
    return hmac.compare_digest(calc, digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: StaffUser) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    # Eskirgan sessiyalarni tozalab turamiz
    db.execute(delete(StaffSession).where(StaffSession.expires_at < now))
    db.add(
        StaffSession(
            token_hash=_token_hash(token),
            user_id=user.id,
            expires_at=now + timedelta(hours=get_settings().session_hours),
        )
    )
    return token


def user_by_token(db: Session, token: str) -> StaffUser | None:
    if not token:
        return None
    sess = db.scalar(select(StaffSession).where(StaffSession.token_hash == _token_hash(token)))
    if sess is None:
        return None
    exp = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc) or not sess.user.is_active:
        return None
    return sess.user


def drop_session(db: Session, token: str) -> None:
    db.execute(delete(StaffSession).where(StaffSession.token_hash == _token_hash(token)))


def drop_all_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(StaffSession).where(StaffSession.user_id == user_id))


# ---------- Parolni taxmin qilishdan himoya (oddiy, bitta server uchun) ----------
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()


def login_locked_for(username: str) -> int:
    """Bloklangan bo'lsa — necha soniya qolganini qaytaradi, aks holda 0."""
    s = get_settings()
    window = s.login_lock_minutes * 60
    with _lock:
        recent = [t for t in _fails.get(username, []) if time.time() - t < window]
        _fails[username] = recent
        if len(recent) >= s.login_max_attempts:
            return int(window - (time.time() - recent[0])) + 1
    return 0


def register_fail(username: str) -> None:
    with _lock:
        _fails.setdefault(username, []).append(time.time())


def reset_fails(username: str) -> None:
    with _lock:
        _fails.pop(username, None)


def ensure_admin(db: Session) -> None:
    """Bazada birorta ham faol admin bo'lmasa — .env'dagi login bilan yaratamiz."""
    exists = db.scalar(
        select(StaffUser.id).where(StaffUser.role == StaffRole.ADMIN, StaffUser.is_active).limit(1)
    )
    if exists:
        link_admin_telegram(db)
        return
    s = get_settings()
    user = db.scalar(select(StaffUser).where(StaffUser.username == s.admin_username))
    if user is None:
        user = StaffUser(username=s.admin_username, full_name="Administrator", role=StaffRole.ADMIN)
        db.add(user)
    user.role, user.is_active = StaffRole.ADMIN, True
    user.password_hash = hash_password(s.admin_password)
    db.commit()
    link_admin_telegram(db)


def link_admin_telegram(db: Session) -> None:
    """ADMIN_TELEGRAM_ID berilgan bo'lsa — uni ADMIN_USERNAME adminiga bog'laydi.
    Shu Telegram ID boshqa xodimda bo'lsa, tegmaymiz."""
    tg_id = get_settings().admin_telegram_id
    if not tg_id:
        return
    admin = db.scalar(select(StaffUser).where(
        StaffUser.username == get_settings().admin_username, StaffUser.role == StaffRole.ADMIN))
    if admin is None or admin.telegram_id == tg_id:
        return
    other = db.scalar(select(StaffUser).where(StaffUser.telegram_id == tg_id, StaffUser.id != admin.id))
    if other is not None:
        return
    admin.telegram_id = tg_id
    db.commit()
