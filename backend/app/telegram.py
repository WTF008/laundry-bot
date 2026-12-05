"""Telegram: xabar yuborish, Mini App initData tekshiruvi, bot buyruqlari."""

import hashlib
import hmac
import json
import logging
import time
from datetime import timezone, timedelta
from urllib.parse import parse_qsl

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import SessionLocal
from .lifecycle import ACTIVE, LABELS
from .models import Customer, DeliveryType, Notification, Order, OrderStatus, StaffRole, StaffUser
from .registration import PhoneLimitError, register_phone
from .schemas import normalize_phone

log = logging.getLogger("laundry.telegram")
TASHKENT = timezone(timedelta(hours=5))
API = "https://api.telegram.org/bot{token}/{method}"


def money(v: int) -> str:
    return f"{v:,}".replace(",", " ") + " so'm"


def local_time(dt) -> str:  # noqa: ANN001
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TASHKENT).strftime("%d.%m.%Y %H:%M")


# ---------------- Xabar matnlari ----------------
def text_created(o: Order) -> str:
    lines = "\n".join(
        f"• {i.garment_name} ({i.service_name}) × {i.quantity} = {money(i.line_total)}" for i in o.items
    )
    extra = ""
    if o.express_fee:
        extra += f"\nEkspress: +{money(o.express_fee)}"
    if o.delivery_fee:
        extra += f"\nKuryer: +{money(o.delivery_fee)}"
    return (
        f"🧺 Buyurtma qabul qilindi: <b>{o.code}</b>\n\n{lines}{extra}\n\n"
        f"Jami: <b>{money(o.total)}</b> ({o.total_pieces} dona)\n"
        f"Tayyor bo'lish vaqti: <b>{local_time(o.promised_at)}</b>\n\n"
        "Kiyimlaringiz tayyor bo'lganda shu yerga xabar yuboramiz."
    )


def text_ready(o: Order) -> str:
    how = "Kuryer tez orada yetkazib beradi." if o.delivery_type.value == "courier" else "Olib ketishingiz mumkin."
    pay = "" if o.is_paid else f"\nTo'lov: <b>{money(o.total)}</b>"
    return f"✅ <b>{o.code}</b> buyurtmangiz tayyor!\n{how}{pay}"


def text_completed(o: Order) -> str:
    return f"🙏 <b>{o.code}</b> buyurtmasi topshirildi. Xizmatimizdan foydalanganingiz uchun rahmat!"


def text_cancelled(o: Order) -> str:
    return f"❌ <b>{o.code}</b> buyurtmasi bekor qilindi. Savollar bo'lsa, biz bilan bog'laning."


def text_status(o: Order) -> str:
    s = f"📦 <b>{o.code}</b> — {LABELS[o.status]}\nJami: {money(o.total)}"
    if o.status in (OrderStatus.ACCEPTED, OrderStatus.IN_PROGRESS):
        s += f"\nTayyor bo'lish vaqti: {local_time(o.promised_at)}"
    return s


def text_delivering(o: Order) -> str:
    pay = "" if o.is_paid else f"\nTo'lov: <b>{money(o.total)}</b> (naqd yoki karta)"
    who = f" ({o.courier_name})" if o.courier_name else ""
    return f"🚚 <b>{o.code}</b>: kuryer{who} yo'lga chiqdi. Tez orada yetkazib beramiz.{pay}"


TEXTS = {
    "created": text_created,
    "delivering": text_delivering,
    "ready": text_ready,
    "completed": text_completed,
    "cancelled": text_cancelled,
}


# ---------------- Yuborish ----------------
def api_call(method: str, payload: dict) -> dict:
    token = get_settings().telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN sozlanmagan")
    r = httpx.post(API.format(token=token, method=method), json=payload, timeout=10)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", f"HTTP {r.status_code}"))
    return data


def send_message(chat_id: int, text: str, reply_markup: dict | None = None) -> None:
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    api_call("sendMessage", payload)


def setup_menu_button() -> None:
    """Chat pastidagi menyu tugmasini (\"Ochish\") Mini App'ga ulaydi.
    WEBAPP_URL bo'sh bo'lsa — oddiy buyruqlar menyusiga qaytaradi."""
    url = get_settings().webapp_url
    if url:
        button = {"type": "web_app", "text": "Ochish", "web_app": {"url": url}}
    else:
        button = {"type": "commands"}
    api_call("setChatMenuButton", {"menu_button": button})
    api_call("setMyCommands", {"commands": [
        {"command": "start", "description": "Boshlash"},
        {"command": "orders", "description": "Faol buyurtmalarim"},
        {"command": "status", "description": "Buyurtma holati: /status LS-00001"},
    ]})


def queue_notification(db: Session, order: Order, kind: str) -> Notification:
    """Bildirishnomani DB'ga yozadi. Yuborish alohida (fon vazifasi), toki
    Telegram sekin ishlasa ham admin javobi kechikmasin."""
    n = Notification(kind=kind, text=TEXTS[kind](order))
    if order.notify_chat_id is None:
        n.state, n.error = "skipped", "Mijoz Telegram botga ulanmagan"
    elif not get_settings().telegram_bot_token:
        n.state, n.error = "skipped", "Bot tokeni sozlanmagan"
    order.notifications.append(n)
    return n


def deliver(notification_id: int) -> None:
    """Fon vazifasi: o'z sessiyasini ochadi."""
    with SessionLocal() as db:
        n = db.get(Notification, notification_id)
        if n is None or n.state != "pending":
            return
        try:
            send_message(n.order.notify_chat_id, n.text)
            n.state, n.error = "sent", None
        except Exception as e:  # noqa: BLE001
            log.warning("Telegram yuborilmadi (notification %s): %s", n.id, e)
            n.state, n.error = "failed", str(e)[:255]
        db.commit()


# ---------------- Mini App initData ----------------
def verify_init_data(init_data: str, max_age: int = 24 * 3600) -> dict | None:
    """https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app"""
    token = get_settings().telegram_bot_token
    if not token or not init_data:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", None)
    if not received:
        return None
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received):
        return None
    if time.time() - int(pairs.get("auth_date", "0")) > max_age:
        return None
    try:
        return json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        return None


# ---------------- Bot buyruqlari ----------------
def _keyboard_contact() -> dict:
    s = get_settings()
    rows = [[{"text": "📱 Telefon raqamni yuborish", "request_contact": True}]]
    if s.webapp_url:
        rows.append([{"text": "🧺 Buyurtma berish", "web_app": {"url": s.webapp_url}}])
    return {"keyboard": rows, "resize_keyboard": True}


HELP = (
    "Assalomu alaykum! Bu kir yuvish xizmati boti.\n\n"
    "1️⃣ Pastdagi tugma orqali telefon raqamingizni yuboring — shunda buyurtmangiz tayyor bo'lganda xabar olasiz.\n"
    "2️⃣ /orders — faol buyurtmalaringiz\n"
    "3️⃣ /status LS-00001 — buyurtma holati"
)


# ---------------- Xodimlar uchun ----------------
ROLE_NAMES = {StaffRole.ADMIN: "Admin", StaffRole.WASHER: "Kir yuvuvchi", StaffRole.COURIER: "Kuryer"}


def _panel_url() -> str:
    url = get_settings().webapp_url.rstrip("/")
    return f"{url}/admin" if url else ""


def _panel_button() -> dict | None:
    url = _panel_url()
    return {"inline_keyboard": [[{"text": "🛠 Panelni ochish", "web_app": {"url": url}}]]} if url else None


def setup_staff_chat(chat_id: int, staff: StaffUser) -> None:
    """Xodim chatida: menyu tugmasi panelni ochadi, buyruqlar ro'yxatida /admin bor."""
    try:
        if url := _panel_url():
            api_call("setChatMenuButton", {"chat_id": chat_id, "menu_button": {
                "type": "web_app", "text": "Panel", "web_app": {"url": url}}})
        api_call("setMyCommands", {
            "scope": {"type": "chat", "chat_id": chat_id},
            "commands": [
                {"command": "admin", "description": f"{ROLE_NAMES.get(staff.role, 'Xodim')} paneli"},
                {"command": "orders", "description": "Faol buyurtmalarim"},
                {"command": "status", "description": "Buyurtma holati: /status LS-00001"},
            ],
        })
    except Exception as e:  # noqa: BLE001
        log.warning("Xodim chatini sozlab bo'lmadi (%s): %s", chat_id, e)


def refresh_all_menu_buttons() -> int:
    """WEBAPP_URL o'zgarganda: barcha ma'lum chatlardagi menyu tugmasini yangi manzilga o'tkazadi."""
    url = get_settings().webapp_url
    if not url:
        return 0
    with SessionLocal() as db:
        staff = {s.telegram_id: s for s in db.scalars(
            select(StaffUser).where(StaffUser.telegram_id.is_not(None), StaffUser.is_active))}
        chats = set(db.scalars(select(Customer.telegram_chat_id).where(Customer.telegram_chat_id.is_not(None))))
        chats |= set(db.scalars(select(Order.telegram_chat_id).where(Order.telegram_chat_id.is_not(None))))
        n = 0
        for chat_id, s in staff.items():
            setup_staff_chat(chat_id, s)
            n += 1
        for chat_id in chats - staff.keys():
            try:
                api_call("setChatMenuButton", {"chat_id": chat_id, "menu_button": {
                    "type": "web_app", "text": "Ochish", "web_app": {"url": url}}})
                n += 1
            except Exception as e:  # noqa: BLE001
                log.warning("Menyu tugmasi (chat %s): %s", chat_id, e)
    return n


def text_new_order_staff(o: Order) -> str:
    lines = [
        f"🆕 <b>Yangi buyurtma {o.code}</b>",
        f"👤 {o.customer.name} · {o.customer.phone}",
        f"🧺 {o.total_pieces} dona · <b>{money(o.total)}</b>",
        f"⏱ Tayyor bo'lishi: {local_time(o.promised_at)}",
    ]
    if o.is_express:
        lines.append("⚡ Ekspress")
    if o.delivery_type == DeliveryType.COURIER:
        lines.append(f"🚚 Kuryer: {o.address or '—'}")
    if o.note:
        lines.append(f"💬 {o.note}")
    return "\n".join(lines)


def notify_staff_new_order(order_id: int) -> None:
    """Fon vazifasi: yangi buyurtma haqida adminlarga, kuryer buyurtmasi bo'lsa kuryerlarga ham xabar."""
    if not get_settings().telegram_bot_token:
        return
    with SessionLocal() as db:
        o = db.get(Order, order_id)
        if o is None:
            return
        roles = [StaffRole.ADMIN] + ([StaffRole.COURIER] if o.delivery_type == DeliveryType.COURIER else [])
        staff = db.scalars(
            select(StaffUser).where(StaffUser.is_active, StaffUser.telegram_id.is_not(None), StaffUser.role.in_(roles))
        ).all()
        text = text_new_order_staff(o)
        for s in staff:
            try:
                send_message(s.telegram_id, text, _panel_button())
            except Exception as e:  # noqa: BLE001
                log.warning("Xodimga xabar yuborilmadi (%s): %s", s.username, e)


def handle_update(db: Session, update: dict) -> None:
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    if not chat_id or chat.get("type") != "private":
        return

    sender = msg.get("from") or {}
    text = (msg.get("text") or "").strip()

    # Kontakt: faqat o'z raqamini ulashga ruxsat (boshqaning kontaktini yuborib bo'lmaydi)
    if contact := msg.get("contact"):
        if contact.get("user_id") != sender.get("id"):
            send_message(chat_id, "Iltimos, faqat o'zingizning raqamingizni yuboring.")
            return
        try:
            phone = normalize_phone(contact.get("phone_number", ""))
        except ValueError:
            send_message(chat_id, "Hozircha faqat O'zbekiston raqamlari (+998) qo'llab-quvvatlanadi.")
            return
        try:
            register_phone(db, sender["id"], phone)
        except PhoneLimitError as e:
            send_message(chat_id, f"⛔ {e}")
            return
        link_chat(db, phone, chat_id, sender.get("first_name") or "Mijoz")
        db.commit()
        send_message(chat_id, f"✅ {phone} raqami ulandi. Buyurtmalar tayyor bo'lganda shu yerga xabar keladi.\n/orders")
        return

    command = text.split()[0].split("@")[0].lower() if text else ""
    customer = db.scalar(select(Customer).where(Customer.telegram_chat_id == chat_id))
    mine = select(Order).where(
        (Order.telegram_chat_id == chat_id)
        | (Order.customer_id == (customer.id if customer else -1))
    )

    # Xodim (Telegram ID akkauntiga bog'langan) — shaxsiy chatda chat_id == user id
    staff = db.scalar(select(StaffUser).where(StaffUser.telegram_id == chat_id, StaffUser.is_active))

    if command == "/admin" or (staff and command in ("/start", "/help")):
        if not staff:
            send_message(chat_id, "Bu buyruq faqat xodimlar uchun.")
            return
        setup_staff_chat(chat_id, staff)
        role = ROLE_NAMES.get(staff.role, "Xodim")
        msg = f"👋 {staff.full_name}, siz <b>{role}</b> sifatida ulangansiz.\nPanel pastdagi «Panel» tugmasi orqali ochiladi."
        if not get_settings().webapp_url:
            msg += "\n\n⚠️ WEBAPP_URL sozlanmagan — panelni Telegram ichida ochib bo'lmaydi."
        send_message(chat_id, msg, _panel_button())
    elif command in ("/start", "/help"):
        send_message(chat_id, HELP, _keyboard_contact())
        if url := get_settings().webapp_url:
            try:  # Shu chat uchun ham "Ochish" menyu tugmasini qo'yamiz
                api_call("setChatMenuButton", {"chat_id": chat_id, "menu_button": {
                    "type": "web_app", "text": "Ochish", "web_app": {"url": url}}})
            except Exception as e:  # noqa: BLE001
                log.warning("Menyu tugmasi (chat %s): %s", chat_id, e)
            send_message(chat_id, "Buyurtma berish uchun ilovani oching 👇", {
                "inline_keyboard": [[{"text": "🧺 Ochish", "web_app": {"url": url}}]]
            })
    elif command == "/orders":
        active = list(db.scalars(mine.where(Order.status.in_(ACTIVE)).order_by(Order.id)))
        if not active and not customer:
            send_message(chat_id, "Avval telefon raqamingizni yuboring.", _keyboard_contact())
            return
        if not active:
            send_message(chat_id, "Faol buyurtmalaringiz yo'q.")
        else:
            send_message(chat_id, "\n\n".join(text_status(o) for o in active))
    elif command == "/status":
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Namuna: /status LS-00001")
            return
        code = parts[1].upper()
        # Boshqa odamning buyurtmasini ko'rsatmaymiz
        order = db.scalar(mine.where(Order.code == code))
        if not order:
            send_message(chat_id, "Bunday buyurtma topilmadi.")
        else:
            send_message(chat_id, text_status(order))
    else:
        send_message(chat_id, HELP, _keyboard_contact())


def link_chat(db: Session, phone: str, chat_id: int, name: str) -> Customer:
    # Bitta chat — bitta raqam: eski bog'lanishni uzamiz
    for other in db.scalars(select(Customer).where(Customer.telegram_chat_id == chat_id)):
        if other.phone != phone:
            other.telegram_chat_id = None
    customer = db.scalar(select(Customer).where(Customer.phone == phone))
    if customer is None:
        customer = Customer(phone=phone, name=name)
        db.add(customer)
    customer.telegram_chat_id = chat_id
    return customer
