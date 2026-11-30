"""Buyurtma holatlari va ruxsat etilgan o'tishlar.

    accepted ──► in_progress ──► ready ──► completed
        │              │
        └──► cancelled ◄┘

Qoidalar:
* Bosqichni sakrab o'tib bo'lmaydi (accepted -> ready emas).
* Tayyor bo'lgan buyurtmani bekor qilib bo'lmaydi — kiyim allaqachon yuvilgan.
* To'lov qilinmagan buyurtma topshirilmaydi (completed).
* completed va cancelled — yakuniy holatlar.
"""

from datetime import datetime, timezone

from .models import Order, OrderStatus, StaffRole, StaffUser, StatusHistory

TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.ACCEPTED: {OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED},
    OrderStatus.IN_PROGRESS: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.COMPLETED},
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}

# Kir yuvuvchi faqat yuvish jarayonini yuritadi: pul, topshirish va bekor qilish — admin ishi
WASHER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.ACCEPTED: {OrderStatus.IN_PROGRESS},
    OrderStatus.IN_PROGRESS: {OrderStatus.READY},
}

# Kuryer faqat tayyor buyurtmani mijozga topshiradi (olib kelish holatni o'zgartirmaydi)
COURIER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.READY: {OrderStatus.COMPLETED},
}

ACTIVE = {OrderStatus.ACCEPTED, OrderStatus.IN_PROGRESS, OrderStatus.READY}

LABELS = {
    OrderStatus.ACCEPTED: "Qabul qilindi",
    OrderStatus.IN_PROGRESS: "Yuvilmoqda",
    OrderStatus.READY: "Tayyor",
    OrderStatus.COMPLETED: "Topshirildi",
    OrderStatus.CANCELLED: "Bekor qilindi",
}


class TransitionError(ValueError):
    pass


def allowed(order: Order, role: StaffRole = StaffRole.ADMIN) -> list[OrderStatus]:
    table = {StaffRole.WASHER: WASHER_TRANSITIONS, StaffRole.COURIER: COURIER_TRANSITIONS}.get(role, TRANSITIONS)
    order_ = [OrderStatus.IN_PROGRESS, OrderStatus.READY, OrderStatus.COMPLETED, OrderStatus.CANCELLED]
    return [s for s in order_ if s in table.get(order.status, set())]


def as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_overdue(order: Order, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return order.status in (OrderStatus.ACCEPTED, OrderStatus.IN_PROGRESS) and as_utc(order.promised_at) < now


def change_status(
    order: Order, new: OrderStatus, comment: str | None = None, by: StaffUser | None = None
) -> StatusHistory:
    old = order.status
    if new == old:
        raise TransitionError(f"Buyurtma allaqachon «{LABELS[old]}» holatida")
    if new not in TRANSITIONS[old]:
        raise TransitionError(f"«{LABELS[old]}» holatidan «{LABELS[new]}» holatiga o'tib bo'lmaydi")
    if by is not None and by.role == StaffRole.WASHER and new not in WASHER_TRANSITIONS.get(old, set()):
        raise TransitionError("Kir yuvuvchi faqat yuvishni boshlashi va «Tayyor» deb belgilashi mumkin")
    if by is not None and by.role == StaffRole.COURIER and new not in COURIER_TRANSITIONS.get(old, set()):
        raise TransitionError("Kuryer faqat tayyor buyurtmani mijozga topshirishi mumkin")
    if new == OrderStatus.COMPLETED and not order.is_paid:
        raise TransitionError("Avval to'lovni qabul qiling, so'ng buyurtmani topshiring")
    if new == OrderStatus.CANCELLED and order.is_paid:
        raise TransitionError("To'langan buyurtmani bekor qilishdan oldin pulni qaytaring")

    now = datetime.now(timezone.utc)
    order.status = new
    if new == OrderStatus.READY:
        order.ready_at = now
    elif new == OrderStatus.COMPLETED:
        order.completed_at = now

    entry = StatusHistory(
        from_status=old,
        to_status=new,
        comment=comment,
        created_at=now,
        changed_by_id=by.id if by else None,
        changed_by_name=by.full_name if by else None,
    )
    order.history.append(entry)
    return entry
