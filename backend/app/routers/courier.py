"""Kuryer paneli: mijozdan kiyimni olib kelish va tayyor kiyimni yetkazib berish.

Jarayon (faqat «Kuryer» bilan berilgan buyurtmalar):
    qabul qilindi ──[Olib keldim]──► kir yuvuvchi navbatiga tushadi
    tayyor ──[Yo'lga chiqdim]──► mijozga xabar ──[Topshirdim (+to'lov)]──► topshirildi
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import telegram
from ..database import get_db
from ..deps import require_courier
from ..models import DeliveryType, Order, OrderStatus, StaffRole, StaffUser
from ..schemas import CourierBoard, CourierOrder, DeliverIn
from ..services import apply_status

router = APIRouter(prefix="/api/courier", tags=["courier"])
TASHKENT = timezone(timedelta(hours=5))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.delivery_type != DeliveryType.COURIER:
        raise HTTPException(404, "Kuryer buyurtmasi topilmadi")
    return order


def _assign(order: Order, me: StaffUser) -> None:
    order.courier_id = me.id
    order.courier_name = me.full_name


def _check_owner(order: Order, me: StaffUser) -> None:
    """Boshqa kuryer olgan buyurtmani faqat admin o'zgartira oladi."""
    if order.courier_id not in (None, me.id) and me.role != StaffRole.ADMIN:
        raise HTTPException(409, f"Bu buyurtmani {order.courier_name or 'boshqa kuryer'} olgan")


@router.get("/board", response_model=CourierBoard)
def board(db: Session = Depends(get_db), _: StaffUser = Depends(require_courier)):
    day_start = _now().astimezone(TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    base = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.customer))
        .where(Order.delivery_type == DeliveryType.COURIER)
    )
    pickups = db.scalars(
        base.where(Order.status == OrderStatus.ACCEPTED, Order.picked_up_at.is_(None))
        .order_by(Order.is_express.desc(), Order.created_at)
    ).all()
    deliveries = db.scalars(
        base.where(Order.status == OrderStatus.READY, Order.out_for_delivery_at.is_(None)).order_by(Order.ready_at)
    ).all()
    on_the_way = db.scalars(
        base.where(Order.status == OrderStatus.READY, Order.out_for_delivery_at.is_not(None))
        .order_by(Order.out_for_delivery_at)
    ).all()
    done = db.scalars(
        base.where(Order.status == OrderStatus.COMPLETED, Order.completed_at >= day_start)
        .order_by(Order.completed_at.desc())
    ).all()
    v = CourierOrder.model_validate
    return CourierBoard(
        pickups=[v(o) for o in pickups],
        deliveries=[v(o) for o in deliveries],
        on_the_way=[v(o) for o in on_the_way],
        done_today=[v(o) for o in done],
    )


@router.post("/orders/{order_id}/picked-up", response_model=CourierOrder)
def picked_up(order_id: int, db: Session = Depends(get_db), me: StaffUser = Depends(require_courier)):
    """Kiyimlar mijozdan olib kelindi — endi kir yuvuvchi navbatida ko'rinadi."""
    order = _get(db, order_id)
    if order.status != OrderStatus.ACCEPTED:
        raise HTTPException(409, "Faqat yangi qabul qilingan buyurtmani olib kelish mumkin")
    if order.picked_up_at is not None:
        raise HTTPException(409, "Bu buyurtma allaqachon olib kelingan")
    order.picked_up_at = _now()
    _assign(order, me)
    db.commit()
    return order


@router.post("/orders/{order_id}/start", response_model=CourierOrder)
def start_delivery(
    order_id: int, bg: BackgroundTasks, db: Session = Depends(get_db), me: StaffUser = Depends(require_courier)
):
    """Kuryer tayyor buyurtmani olib, yo'lga chiqdi — mijozga xabar boradi."""
    order = _get(db, order_id)
    if order.status != OrderStatus.READY:
        raise HTTPException(409, "Buyurtma hali tayyor emas")
    if order.out_for_delivery_at is not None:
        _check_owner(order, me)
        raise HTTPException(409, "Bu buyurtma allaqachon yo'lda")
    order.out_for_delivery_at = _now()
    _assign(order, me)
    note = telegram.queue_notification(db, order, "delivering")
    db.commit()
    if note.state == "pending":
        bg.add_task(telegram.deliver, note.id)
    return order


@router.post("/orders/{order_id}/return", response_model=CourierOrder)
def return_back(order_id: int, db: Session = Depends(get_db), me: StaffUser = Depends(require_courier)):
    """Yetkazib bo'lmadi (mijoz uyda yo'q va h.k.) — buyurtma yana «Yetkazish» ro'yxatiga qaytadi."""
    order = _get(db, order_id)
    if order.status != OrderStatus.READY or order.out_for_delivery_at is None:
        raise HTTPException(409, "Buyurtma yo'lda emas")
    _check_owner(order, me)
    order.out_for_delivery_at = None
    order.courier_id = order.courier_name = None
    db.commit()
    return order


@router.post("/orders/{order_id}/deliver", response_model=CourierOrder)
def deliver(
    order_id: int,
    body: DeliverIn,
    bg: BackgroundTasks,
    db: Session = Depends(get_db),
    me: StaffUser = Depends(require_courier),
):
    """Mijozga topshirildi. To'lanmagan bo'lsa — shu yerda to'lov qabul qilinadi."""
    order = _get(db, order_id)
    if order.status != OrderStatus.READY or order.out_for_delivery_at is None:
        raise HTTPException(409, "Avval «Yo'lga chiqdim» tugmasini bosing")
    _check_owner(order, me)
    if not order.is_paid:
        if body.method is None:
            raise HTTPException(422, "To'lov usulini tanlang: naqd yoki karta")
        order.is_paid = True
        order.payment_method = body.method
        order.paid_at = _now()
        order.collected_amount = order.total
    apply_status(db, order, OrderStatus.COMPLETED, me, bg, "Kuryer topshirdi")
    return order
