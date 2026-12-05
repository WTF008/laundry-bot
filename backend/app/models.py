import enum
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrderStatus(str, enum.Enum):
    ACCEPTED = "accepted"        # Qabul qilindi
    IN_PROGRESS = "in_progress"  # Yuvilmoqda
    READY = "ready"              # Tayyor — mijozga xabar yuboriladi
    COMPLETED = "completed"      # Mijozga topshirildi
    CANCELLED = "cancelled"      # Bekor qilindi


class DeliveryType(str, enum.Enum):
    PICKUP = "pickup"    # Mijoz o'zi olib ketadi
    COURIER = "courier"  # Kuryer yetkazadi


class StaffRole(str, enum.Enum):
    ADMIN = "admin"      # Hamma narsa: buyurtmalar, to'lov, narxlar, xodimlar
    WASHER = "washer"    # Kir yuvuvchi: faqat yuvish jarayoni (qabul -> yuvilmoqda -> tayyor)
    COURIER = "courier"  # Kuryer: mijozdan olib kelish va tayyor kiyimni yetkazish


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Telegram orqali parolsiz kirish va bildirishnomalar uchun (Mini App initData bilan tasdiqlanadi)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sessions: Mapped[list["StaffSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class StaffSession(Base):
    """Kirish sessiyasi. Tokenning o'zi emas, SHA-256 xeshi saqlanadi."""

    __tablename__ = "staff_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[StaffUser] = relationship(back_populates="sessions")


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    orders: Mapped[list["Order"]] = relationship(back_populates="customer")


class TelegramPhone(Base):
    """Qaysi Telegram akkaunt qaysi raqamlar bilan ro'yxatdan o'tgan.
    Bitta Telegram ID uchun raqamlar soni cheklangan (MAX_PHONES_PER_TELEGRAM)."""

    __tablename__ = "telegram_phones"
    __table_args__ = (UniqueConstraint("telegram_id", "phone", name="uq_telegram_phone"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    phone: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GarmentType(Base):
    """Kiyim turi: ko'ylak, shim, palto..."""

    __tablename__ = "garment_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    icon: Mapped[str] = mapped_column(String(8), default="👕")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    prices: Mapped[list["PriceItem"]] = relationship(back_populates="garment", cascade="all, delete-orphan")


class ServiceType(Base):
    """Xizmat turi: yuvish, quruq tozalash, dazmollash..."""

    __tablename__ = "service_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    turnaround_hours: Mapped[int] = mapped_column(Integer)  # Standart bajarilish muddati
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    prices: Mapped[list["PriceItem"]] = relationship(back_populates="service", cascade="all, delete-orphan")


class PriceItem(Base):
    """Narxlar jadvali: (kiyim turi x xizmat) -> 1 dona narxi.
    Juftlik bo'lmasa — bu kiyimga bu xizmat ko'rsatilmaydi."""

    __tablename__ = "price_items"
    __table_args__ = (UniqueConstraint("garment_id", "service_id", name="uq_garment_service"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    garment_id: Mapped[int] = mapped_column(ForeignKey("garment_types.id", ondelete="CASCADE"))
    service_id: Mapped[int] = mapped_column(ForeignKey("service_types.id", ondelete="CASCADE"))
    price: Mapped[int] = mapped_column(Integer)  # so'm, 1 dona uchun

    garment: Mapped[GarmentType] = relationship(back_populates="prices")
    service: Mapped[ServiceType] = relationship(back_populates="prices")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True, default="")
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus), default=OrderStatus.ACCEPTED, index=True)

    is_express: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_type: Mapped[DeliveryType] = mapped_column(Enum(DeliveryType), default=DeliveryType.PICKUP)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Kuryer uchun xaritadagi nuqta (OpenStreetMap)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Kuryer jarayoni: mijozdan olib kelindi -> (yuvildi) -> yo'lga chiqdi -> topshirildi
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    out_for_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    courier_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    courier_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Kuryer topshirishda mijozdan olgan summa (kassaga topshirish hisobi uchun)
    collected_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Mini App orqali berilgan buyurtma: xabar shu chatga boradi.
    # Mijoz darajasidagi bog'lanish (Customer.telegram_chat_id) faqat tasdiqlangan kontakt orqali.
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)

    # Summalar buyurtma paytida qotiriladi (narx o'zgarsa ham eski buyurtma o'zgarmaydi)
    items_total: Mapped[int] = mapped_column(Integer)
    express_fee: Mapped[int] = mapped_column(Integer, default=0)
    delivery_fee: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)

    is_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_method: Mapped[PaymentMethod | None] = mapped_column(Enum(PaymentMethod), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    promised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # Va'da qilingan tayyor bo'lish vaqti
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    customer: Mapped[Customer] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    history: Mapped[list["StatusHistory"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="StatusHistory.id"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="Notification.id"
    )

    @property
    def notify_chat_id(self) -> int | None:
        return self.telegram_chat_id or self.customer.telegram_chat_id

    @property
    def telegram_linked(self) -> bool:
        return self.notify_chat_id is not None

    @property
    def total_pieces(self) -> int:
        return sum(i.quantity for i in self.items)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    garment_id: Mapped[int] = mapped_column(ForeignKey("garment_types.id"))
    service_id: Mapped[int] = mapped_column(ForeignKey("service_types.id"))
    # Nomlar ham qotiriladi — katalogdagi nom o'zgarsa, chek o'zgarmasin
    garment_name: Mapped[str] = mapped_column(String(80))
    service_name: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    line_total: Mapped[int] = mapped_column(Integer)

    order: Mapped[Order] = relationship(back_populates="items")


class StatusHistory(Base):
    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    from_status: Mapped[OrderStatus | None] = mapped_column(Enum(OrderStatus), nullable=True)
    to_status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus))
    comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Kim o'zgartirdi (xodim o'chirilsa ham ism tarixda qoladi)
    changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    changed_by_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[Order] = relationship(back_populates="history")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(20), default="telegram")
    kind: Mapped[str] = mapped_column(String(30))  # created | ready | completed | cancelled
    text: Mapped[str] = mapped_column(Text)
    # pending | sent | failed | skipped (mijozda Telegram ulanmagan)
    state: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[Order] = relationship(back_populates="notifications")
