"""Ro'yxatdan o'tish cheklovi: bitta Telegram ID ko'pi bilan N ta turli raqam (standart 2).

Raqam ro'yxatga ikki joyda tushadi:
  * botda «📱 Telefon raqamni yuborish» (kontakt ulash);
  * Mini App ichidan buyurtma berilganda (initData tasdiqlangan bo'lsa).
Avval ishlatilgan raqam bilan qayta kelish yangi so'rov hisoblanmaydi.
Limitdan oshgan raqam bloklanadi. Faol xodimlar (admin, kuryer...) mijozlar
nomidan buyurtma bera olishi uchun cheklovdan ozod.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Customer, Order, StaffUser, TelegramPhone


class PhoneLimitError(Exception):
    def __init__(self, phones: list[str]):
        self.phones = phones
        super().__init__(limit_message(phones))


def pretty_phone(phone: str) -> str:
    """'+998901234567' -> '+998 90 123 45 67'"""
    d = phone.lstrip("+")
    if len(d) == 12:
        return f"+{d[:3]} {d[3:5]} {d[5:8]} {d[8:10]} {d[10:]}"
    return phone


def limit_message(phones: list[str]) -> str:
    n = get_settings().max_phones_per_telegram
    used = ", ".join(pretty_phone(p) for p in phones)
    return (
        f"Bitta Telegram akkauntdan ko'pi bilan {n} ta raqam bilan ro'yxatdan o'tish mumkin. "
        f"Siz allaqachon shu raqamlar bilan ro'yxatdan o'tgansiz: {used}. "
        "Shulardan birini ishlating yoki administrator bilan bog'laning."
    )


def registered_phones(db: Session, telegram_id: int) -> list[str]:
    return list(db.scalars(
        select(TelegramPhone.phone).where(TelegramPhone.telegram_id == telegram_id).order_by(TelegramPhone.id)
    ))


def _is_staff(db: Session, telegram_id: int) -> bool:
    return db.scalar(
        select(StaffUser.id).where(StaffUser.telegram_id == telegram_id, StaffUser.is_active)
    ) is not None


def register_phone(db: Session, telegram_id: int, phone: str) -> None:
    """Raqamni shu Telegram ID'ga yozadi. Limitdan oshsa — PhoneLimitError.
    Commit qilmaydi: chaqiruvchi o'z tranzaksiyasi bilan birga saqlaydi."""
    phones = registered_phones(db, telegram_id)
    if phone in phones:
        return
    if len(phones) >= get_settings().max_phones_per_telegram and not _is_staff(db, telegram_id):
        raise PhoneLimitError(phones)
    db.add(TelegramPhone(telegram_id=telegram_id, phone=phone))
    db.flush()


def backfill(db: Session) -> int:
    """Ishga tushganda: cheklov qo'shilishidan oldingi bog'lanishlarni ham ro'yxatga yozadi
    (bot orqali ulangan mijozlar va Mini App buyurtmalari). Takroriy ishga tushirish xavfsiz."""
    def rows(stmt) -> set[tuple[int, str]]:  # noqa: ANN001
        return {tuple(r) for r in db.execute(stmt)}

    pairs = rows(select(Customer.telegram_chat_id, Customer.phone).where(Customer.telegram_chat_id.is_not(None)))
    pairs |= rows(
        select(Order.telegram_chat_id, Customer.phone).join(Customer).where(Order.telegram_chat_id.is_not(None))
    )
    if not pairs:
        return 0
    known = rows(select(TelegramPhone.telegram_id, TelegramPhone.phone))
    new = sorted(pairs - known)
    db.add_all(TelegramPhone(telegram_id=t, phone=p) for t, p in new)
    db.commit()
    return len(new)
