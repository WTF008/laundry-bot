from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Laundry Service"
    database_url: str = "sqlite:///./laundry.db"
    cors_origins: str = "http://localhost:5173"

    # Birinchi ishga tushishda yaratiladigan admin (bazada admin bo'lmasa)
    admin_username: str = "admin"
    admin_password: str = "admin12345"
    admin_telegram_id: int | None = None   # Adminning Telegram ID'si (botda panel tugmasi uchun)
    session_hours: int = 24          # Kirish qancha vaqt amal qiladi
    login_max_attempts: int = 5      # Ketma-ket noto'g'ri parol soni
    login_lock_minutes: int = 5      # Shundan keyin bloklanish vaqti

    # Narx qoidalari (so'mda)
    express_multiplier: float = 1.5      # Ekspress: narx x1.5, muddat 2 baravar qisqa
    courier_fee: int = 15_000            # Kuryer yetkazib berish narxi
    free_courier_from: int = 200_000     # Shu summadan boshlab kuryer bepul
    # Ish vaqti (Toshkent vaqti). Tayyor bo'lish vaqti doim shu oraliqqa tushadi
    work_start_hour: int = 9
    work_end_hour: int = 20
    max_qty_per_line: int = 100
    max_lines_per_order: int = 50

    # Telegram
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = "webhook-secret"
    webapp_url: str = ""                 # Mini App manzili (https://...)
    # Bitta Telegram akkaunt nechta turli raqam bilan ro'yxatdan o'ta oladi (keyingisi bloklanadi)
    max_phones_per_telegram: int = 2
    # Backendning ochiq manzili. Render'da RENDER_EXTERNAL_URL avtomatik beriladi.
    # Token va shu manzil bo'lsa, ishga tushganda Telegram webhook o'zi o'rnatiladi.
    public_api_url: str = ""
    render_external_url: str = ""

    @property
    def db_url(self) -> str:
        # Ba'zi xizmatlar "postgres://" beradi, SQLAlchemy esa "postgresql://" kutadi
        u = self.database_url
        return "postgresql://" + u[len("postgres://"):] if u.startswith("postgres://") else u

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
