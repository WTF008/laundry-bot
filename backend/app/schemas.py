import re
from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator

from .models import DeliveryType, OrderStatus, PaymentMethod, StaffRole


def _as_utc(dt: datetime) -> str:
    # SQLite timezone'ni saqlamaydi — barcha vaqtlar UTC'da yoziladi
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


UtcDatetime = Annotated[datetime, PlainSerializer(_as_utc, return_type=str)]

PHONE_RE = re.compile(r"^\+998\d{9}$")


def normalize_phone(raw: str) -> str:
    """'90 123 45 67', '+998 (90) 123-45-67', '998901234567' -> '+998901234567'"""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9:
        digits = "998" + digits
    phone = "+" + digits
    if not PHONE_RE.match(phone):
        raise ValueError("Telefon raqam noto'g'ri. Namuna: +998 90 123 45 67")
    return phone


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Katalog ----------
class ServiceOut(ORM):
    id: int
    code: str
    name: str
    turnaround_hours: int
    is_active: bool


class PriceOut(BaseModel):
    service_id: int
    price: int


class GarmentOut(ORM):
    id: int
    name: str
    icon: str
    is_active: bool
    prices: list[PriceOut]


class CatalogOut(BaseModel):
    services: list[ServiceOut]
    garments: list[GarmentOut]
    express_multiplier: float
    courier_fee: int
    free_courier_from: int


# ---------- Buyurtma kiritish ----------
class OrderItemIn(BaseModel):
    garment_id: int
    service_id: int
    quantity: int = Field(ge=1)


class QuoteIn(BaseModel):
    items: list[OrderItemIn] = Field(min_length=1)
    is_express: bool = False
    delivery_type: DeliveryType = DeliveryType.PICKUP


class OrderCreate(QuoteIn):
    customer_name: str = Field(min_length=2, max_length=100)
    phone: str
    address: str | None = Field(default=None, max_length=255)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("customer_name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Ism kamida 2 ta belgidan iborat bo'lsin")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return normalize_phone(v)

    @field_validator("address", "note")
    @classmethod
    def _blank_to_none(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _address_for_courier(self) -> "OrderCreate":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Lokatsiya to'liq emas")
        if self.delivery_type == DeliveryType.COURIER:
            if self.latitude is None:
                raise ValueError("Kuryer uchun xaritada lokatsiyani belgilang")
            if not self.address:
                raise ValueError("Kuryer uchun manzil kiritilishi shart")
            self.latitude, self.longitude = round(self.latitude, 6), round(self.longitude, 6)
        else:
            self.address = self.latitude = self.longitude = None
        return self


class QuoteLine(BaseModel):
    garment_id: int
    service_id: int
    garment_name: str
    service_name: str
    quantity: int
    unit_price: int
    line_total: int


class QuoteOut(BaseModel):
    lines: list[QuoteLine]
    total_pieces: int
    items_total: int
    express_fee: int
    delivery_fee: int
    total: int
    promised_at: UtcDatetime
    turnaround_hours: int


# ---------- Buyurtma chiqishi ----------
class OrderItemOut(ORM):
    garment_name: str
    service_name: str
    quantity: int
    unit_price: int
    line_total: int


class HistoryOut(ORM):
    from_status: OrderStatus | None
    to_status: OrderStatus
    comment: str | None
    created_at: UtcDatetime


class HistoryAdmin(HistoryOut):
    changed_by_name: str | None


class NotificationOut(ORM):
    kind: str
    state: str
    error: str | None
    created_at: UtcDatetime


class CustomerOut(ORM):
    id: int
    name: str
    phone: str
    telegram_linked: bool = False

    @model_validator(mode="before")
    @classmethod
    def _linked(cls, data):  # noqa: ANN001
        if hasattr(data, "telegram_chat_id"):
            return {
                "id": data.id,
                "name": data.name,
                "phone": data.phone,
                "telegram_linked": data.telegram_chat_id is not None,
            }
        return data


class OrderPublic(ORM):
    """Mijozga ko'rsatiladigan ma'lumot."""

    code: str
    status: OrderStatus
    is_express: bool
    delivery_type: DeliveryType
    address: str | None
    latitude: float | None = None
    longitude: float | None = None
    items: list[OrderItemOut]
    total_pieces: int
    items_total: int
    express_fee: int
    delivery_fee: int
    total: int
    is_paid: bool
    created_at: UtcDatetime
    promised_at: UtcDatetime
    ready_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    history: list[HistoryOut]
    telegram_linked: bool = False


class OrderAdmin(OrderPublic):
    id: int
    customer: CustomerOut
    note: str | None
    payment_method: PaymentMethod | None
    paid_at: UtcDatetime | None
    history: list[HistoryAdmin]
    notifications: list[NotificationOut]
    allowed_transitions: list[OrderStatus] = []
    is_overdue: bool = False
    picked_up_at: UtcDatetime | None = None
    out_for_delivery_at: UtcDatetime | None = None
    courier_name: str | None = None


class OrderListItem(ORM):
    id: int
    code: str
    status: OrderStatus
    customer: CustomerOut
    total_pieces: int
    total: int
    is_paid: bool
    is_express: bool
    delivery_type: DeliveryType
    created_at: UtcDatetime
    promised_at: UtcDatetime
    is_overdue: bool = False


class OrderPage(BaseModel):
    items: list[OrderListItem]
    total: int
    page: int
    page_size: int


# ---------- Admin amallari ----------
class StatusChangeIn(BaseModel):
    status: OrderStatus
    comment: str | None = Field(default=None, max_length=255)


class PaymentIn(BaseModel):
    method: PaymentMethod


class GarmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    icon: str = Field(default="👕", max_length=8)


class GarmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    icon: str | None = Field(default=None, max_length=8)
    is_active: bool | None = None


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    turnaround_hours: int | None = Field(default=None, ge=1, le=24 * 14)
    is_active: bool | None = None


class PriceSet(BaseModel):
    garment_id: int
    service_id: int
    # None — bu kiyim uchun xizmatni o'chirish
    price: int | None = Field(default=None, ge=1000, le=10_000_000)


class StatsOut(BaseModel):
    by_status: dict[str, int]
    active_orders: int
    overdue_orders: int
    today_orders: int
    today_revenue: int        # Bugun to'langan summa
    unpaid_ready_total: int   # Tayyor, lekin to'lanmagan


# ---------- Xodimlar ----------
USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,40}$")


class LoginIn(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=128)


class StaffOut(ORM):
    id: int
    username: str
    full_name: str
    role: StaffRole
    is_active: bool
    telegram_id: int | None = None
    created_at: UtcDatetime


class LoginOut(BaseModel):
    token: str
    user: StaffOut


class StaffCreate(BaseModel):
    username: str
    full_name: str = Field(min_length=2, max_length=100)
    role: StaffRole = StaffRole.WASHER
    password: str = Field(min_length=6, max_length=128)
    telegram_id: int | None = Field(default=None, ge=1, le=10**15)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("Login 3-40 belgi: lotin harflari, raqam, _ yoki .")
        return v

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())


class StaffUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    role: StaffRole | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)
    # Maydon yuborilsa o'zgartiriladi; null — Telegram bog'lanishini olib tashlash
    telegram_id: int | None = Field(default=None, ge=1, le=10**15)


class PasswordChange(BaseModel):
    old_password: str = Field(max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


# ---------- Kir yuvuvchi ko'radigan buyurtma (pul va telefonsiz) ----------
class WasherItem(ORM):
    garment_name: str
    service_name: str
    quantity: int


class WasherOrder(ORM):
    id: int
    code: str
    status: OrderStatus
    is_express: bool
    note: str | None
    items: list[WasherItem]
    total_pieces: int
    created_at: UtcDatetime
    promised_at: UtcDatetime
    ready_at: UtcDatetime | None
    is_overdue: bool = False
    allowed_transitions: list[OrderStatus] = []


# ---------- Kuryer ko'radigan buyurtma (manzil, telefon va olinadigan summa bilan) ----------
class CourierOrder(ORM):
    id: int
    code: str
    status: OrderStatus
    is_express: bool
    customer: CustomerOut
    address: str | None
    latitude: float | None
    longitude: float | None
    note: str | None
    items: list[WasherItem]
    total_pieces: int
    total: int
    is_paid: bool
    created_at: UtcDatetime
    promised_at: UtcDatetime
    ready_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    picked_up_at: UtcDatetime | None
    out_for_delivery_at: UtcDatetime | None
    courier_id: int | None
    courier_name: str | None
    payment_method: PaymentMethod | None
    collected_amount: int | None


class CourierBoard(BaseModel):
    pickups: list[CourierOrder]       # Mijozdan olib kelish kerak
    deliveries: list[CourierOrder]    # Tayyor — yetkazishni kutmoqda
    on_the_way: list[CourierOrder]    # Yo'lda
    done_today: list[CourierOrder]    # Bugun topshirilgan


class DeliverIn(BaseModel):
    # To'lanmagan bo'lsa — kuryer pulni qanday olganini ko'rsatadi
    method: PaymentMethod | None = None


class WasherBoard(BaseModel):
    queue: list[WasherOrder]        # Qabul qilingan — navbatda
    in_progress: list[WasherOrder]  # Yuvilmoqda
    ready_today: list[WasherOrder]  # Bugun tayyor qilinganlar
