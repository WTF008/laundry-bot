import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import registration
from .config import get_settings
from .auth import ensure_admin
from .database import Base, SessionLocal, add_missing_columns, engine
from .routers import admin, auth, bot, courier, public, washer
from .seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # Telegram URL'ida bot tokeni bor — logga chiqmasin
settings = get_settings()


def _setup_telegram() -> None:
    """Production: webhook va menyu tugmasini avtomatik o'rnatadi (lokal polling'da ishlamaydi)."""
    from . import telegram

    base = (settings.public_api_url or settings.render_external_url).rstrip("/")
    if not settings.telegram_bot_token or not base:
        return
    log = logging.getLogger("laundry.telegram")
    try:
        url = f"{base}/api/telegram/webhook/{settings.telegram_webhook_secret}"
        telegram.api_call("setWebhook", {"url": url, "drop_pending_updates": False})
        telegram.setup_menu_button()
        log.info("Telegram webhook o'rnatildi: %s/api/telegram/webhook/***", base)
    except Exception as e:  # noqa: BLE001
        log.warning("Telegram webhook o'rnatilmadi: %s", e)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    add_missing_columns()
    with SessionLocal() as db:
        seed(db)
        ensure_admin(db)
        registration.backfill(db)
    if settings.admin_password == "admin12345":
        logging.getLogger("laundry").warning(
            "Admin paroli standart (admin12345)! Kirgach, darhol o'zgartiring."
        )
    threading.Thread(target=_setup_telegram, daemon=True).start()
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(public.router)
app.include_router(auth.router)
app.include_router(washer.router)
app.include_router(courier.router)
app.include_router(admin.router)
app.include_router(bot.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
