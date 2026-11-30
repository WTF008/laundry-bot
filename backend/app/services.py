"""Holatni o'zgartirish + bildirishnoma: admin va kir yuvuvchi uchun umumiy."""

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from . import telegram
from .lifecycle import TransitionError, change_status
from .models import Order, OrderStatus, StaffUser

NOTIFY_ON = {
    OrderStatus.READY: "ready",
    OrderStatus.COMPLETED: "completed",
    OrderStatus.CANCELLED: "cancelled",
}


def apply_status(
    db: Session,
    order: Order,
    new: OrderStatus,
    by: StaffUser,
    bg: BackgroundTasks,
    comment: str | None = None,
) -> None:
    try:
        change_status(order, new, comment, by=by)
    except TransitionError as e:
        raise HTTPException(409, str(e)) from e
    note = telegram.queue_notification(db, order, NOTIFY_ON[new]) if new in NOTIFY_ON else None
    db.commit()
    if note is not None and note.state == "pending":
        bg.add_task(telegram.deliver, note.id)
