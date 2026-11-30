"""Lokal ishlab chiqish uchun: webhook o'rniga long-polling.

    python -m app.bot_polling

Production'da webhook ishlating (README'ga qarang)."""

import logging
import time

import httpx

from . import telegram
from .config import get_settings
from .database import Base, SessionLocal, add_missing_columns, engine

log = logging.getLogger("laundry.polling")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # URL'da token bor — logga chiqarmaymiz
    token = get_settings().telegram_bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN .env faylida ko'rsatilmagan")
    Base.metadata.create_all(engine)
    add_missing_columns()
    telegram.api_call("deleteWebhook", {})
    try:
        telegram.setup_menu_button()
        log.info("Menyu tugmasi: %s", get_settings().webapp_url or "(WEBAPP_URL bo'sh — buyruqlar menyusi)")
    except Exception as e:  # noqa: BLE001
        log.warning("Menyu tugmasini o'rnatib bo'lmadi: %s", e)
    log.info("Bot ishga tushdi (polling). To'xtatish: Ctrl+C")
    offset = 0
    while True:
        try:
            r = httpx.post(
                telegram.API.format(token=token, method="getUpdates"),
                json={"offset": offset, "timeout": 30, "allowed_updates": ["message"]},
                timeout=40,
            ).json()
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                with SessionLocal() as db:
                    try:
                        telegram.handle_update(db, upd)
                    except Exception:  # noqa: BLE001
                        log.exception("Update xatosi")
                        db.rollback()
        except httpx.HTTPError as e:
            log.warning("Tarmoq xatosi: %s — 5 soniyadan keyin qayta urinamiz", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
