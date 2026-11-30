from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    create_session,
    drop_all_sessions,
    drop_session,
    hash_password,
    login_locked_for,
    register_fail,
    reset_fails,
    verify_password,
)
from .. import telegram
from ..database import get_db
from ..deps import bearer, current_staff
from ..models import StaffUser
from ..schemas import LoginIn, LoginOut, PasswordChange, StaffOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    if wait := login_locked_for(username):
        raise HTTPException(429, f"Juda ko'p urinish. {wait // 60 + 1} daqiqadan so'ng qayta urinib ko'ring")
    user = db.scalar(select(StaffUser).where(StaffUser.username == username))
    # Login yoki parol — qaysi biri xato ekanini aytmaymiz
    if user is None or not verify_password(body.password, user.password_hash):
        register_fail(username)
        raise HTTPException(401, "Login yoki parol noto'g'ri")
    if not user.is_active:
        raise HTTPException(403, "Hisobingiz o'chirilgan. Administratorga murojaat qiling")
    reset_fails(username)
    token = create_session(db, user)
    db.commit()
    return LoginOut(token=token, user=StaffOut.model_validate(user))


@router.post("/telegram", response_model=LoginOut)
def telegram_login(x_telegram_init_data: str = Header(default=""), db: Session = Depends(get_db)):
    """Mini App ichidan parolsiz kirish: Telegram imzosi (initData) tekshiriladi va
    Telegram ID xodimga bog'langan bo'lsa — sessiya ochiladi."""
    tg_user = telegram.verify_init_data(x_telegram_init_data)
    if not tg_user or not tg_user.get("id"):
        raise HTTPException(401, "Telegram ma'lumoti tasdiqlanmadi")
    user = db.scalar(select(StaffUser).where(StaffUser.telegram_id == tg_user["id"]))
    if user is None:
        raise HTTPException(404, "Bu Telegram akkaunt xodimga bog'lanmagan")
    if not user.is_active:
        raise HTTPException(403, "Hisobingiz o'chirilgan. Administratorga murojaat qiling")
    token = create_session(db, user)
    db.commit()
    return LoginOut(token=token, user=StaffOut.model_validate(user))


@router.get("/me", response_model=StaffOut)
def me(user: StaffUser = Depends(current_staff)):
    return user


@router.post("/logout", status_code=204)
def logout(token: str = Depends(bearer), db: Session = Depends(get_db)):
    drop_session(db, token)
    db.commit()


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChange,
    user: StaffUser = Depends(current_staff),
    db: Session = Depends(get_db),
):
    """Parol o'zgargach barcha qurilmalardagi sessiyalar yopiladi — yangi parol bilan qayta kiriladi."""
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "Joriy parol noto'g'ri")
    user.password_hash = hash_password(body.new_password)
    drop_all_sessions(db, user.id)
    db.commit()
