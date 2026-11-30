"""Kir yuvuvchi paneli. Bu yerda pul, telefon raqam va manzil umuman qaytarilmaydi."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import require_washer
from ..lifecycle import allowed, is_overdue
from ..models import DeliveryType, Order, OrderStatus, StaffRole, StaffUser
from ..schemas import StatusChangeIn, WasherBoard, WasherOrder
from ..services import apply_status

router = APIRouter(prefix="/api/washer", tags=["washer"])
TASHKENT = timezone(timedelta(hours=5))


def _view(o: Order) -> WasherOrder:
    w = WasherOrder.model_validate(o)
    w.is_overdue = is_overdue(o)
    w.allowed_transitions = allowed(o, StaffRole.WASHER)
    return w


@router.get("/board", response_model=WasherBoard)
def board(db: Session = Depends(get_db), _: StaffUser = Depends(require_washer)):
    day_start = (
        datetime.now(timezone.utc)
        .astimezone(TASHKENT)
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .astimezone(timezone.utc)
    )
    base = select(Order).options(selectinload(Order.items))
    # Navbat tartibi: avval ekspress, keyin va'da qilingan vaqt bo'yicha eng yaqini
    urgent = (Order.is_express.desc(), Order.promised_at, Order.id)
    # Kuryer buyurtmasi kiyimlar olib kelingandan keyingina navbatga tushadi
    at_shop = (Order.delivery_type != DeliveryType.COURIER) | Order.picked_up_at.is_not(None)
    queue = db.scalars(base.where(Order.status == OrderStatus.ACCEPTED, at_shop).order_by(*urgent)).all()
    working = db.scalars(base.where(Order.status == OrderStatus.IN_PROGRESS).order_by(*urgent)).all()
    ready = db.scalars(
        base.where(Order.ready_at >= day_start, Order.status.in_([OrderStatus.READY, OrderStatus.COMPLETED]))
        .order_by(Order.ready_at.desc())
    ).all()
    return WasherBoard(
        queue=[_view(o) for o in queue],
        in_progress=[_view(o) for o in working],
        ready_today=[_view(o) for o in ready],
    )


@router.post("/orders/{order_id}/status", response_model=WasherOrder)
def set_status(
    order_id: int,
    body: StatusChangeIn,
    bg: BackgroundTasks,
    db: Session = Depends(get_db),
    me: StaffUser = Depends(require_washer),
):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Buyurtma topilmadi")
    if body.status not in (OrderStatus.IN_PROGRESS, OrderStatus.READY):
        raise HTTPException(403, "Kir yuvuvchi faqat yuvishni boshlashi va «Tayyor» deb belgilashi mumkin")
    if (
        body.status == OrderStatus.IN_PROGRESS
        and order.delivery_type == DeliveryType.COURIER
        and order.picked_up_at is None
    ):
        raise HTTPException(409, "Kiyimlarni kuryer hali olib kelmagan")
    apply_status(db, order, body.status, me, bg, body.comment)
    return _view(order)
