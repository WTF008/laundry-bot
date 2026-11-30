import logging
import secrets

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import telegram
from ..config import get_settings
from ..database import get_db

router = APIRouter(prefix="/api/telegram", tags=["telegram"])
log = logging.getLogger("laundry.telegram")


@router.post("/webhook/{secret}")
def webhook(secret: str, update: dict = Body(...), db: Session = Depends(get_db)):
    # Sinxron funksiya: FastAPI uni threadpool'da ishlatadi, event loop bloklanmaydi
    if not secrets.compare_digest(secret, get_settings().telegram_webhook_secret):
        raise HTTPException(404)
    try:
        telegram.handle_update(db, update)
    except Exception:  # noqa: BLE001 — Telegram'ga doim 200 qaytaramiz, aks holda u qayta-qayta yuboradi
        log.exception("Update qayta ishlanmadi")
        db.rollback()
    return {"ok": True}
