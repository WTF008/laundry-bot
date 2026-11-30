from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .. import telegram
from ..auth import drop_all_sessions, hash_password
from ..database import get_db
from ..deps import require_admin
from ..lifecycle import ACTIVE, allowed, is_overdue
from ..models import (
    Customer,
    GarmentType,
    Order,
    OrderStatus,
    PriceItem,
    ServiceType,
    StaffRole,
    StaffUser,
    StatusHistory,
)
from ..services import apply_status
from ..schemas import (
    GarmentCreate,
    GarmentOut,
    GarmentUpdate,
    OrderAdmin,
    OrderListItem,
    OrderPage,
    PaymentIn,
    PriceOut,
    PriceSet,
    ServiceOut,
    ServiceUpdate,
    StaffCreate,
    StaffOut,
    StaffUpdate,
    StatsOut,
    StatusChangeIn,
)

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])
TASHKENT = timezone(timedelta(hours=5))


def _get_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Buyurtma topilmadi")
    return order


def _admin_view(order: Order) -> OrderAdmin:
    out = OrderAdmin.model_validate(order)
    out.allowed_transitions = allowed(order)
    out.is_overdue = is_overdue(order)
    return out


# ---------------- Buyurtmalar ----------------
@router.get("/orders", response_model=OrderPage)
def list_orders(
    status: OrderStatus | None = None,
    active_only: bool = False,
    q: str | None = Query(default=None, max_length=50),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Order).join(Customer)
    if status:
        stmt = stmt.where(Order.status == status)
    elif active_only:
        stmt = stmt.where(Order.status.in_(ACTIVE))
    if q and (q := q.strip()):
        digits = "".join(c for c in q if c.isdigit())
        conds = [Order.code.ilike(f"%{q}%"), Customer.name.ilike(f"%{q}%")]
        if len(digits) >= 3:
            conds.append(Customer.phone.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(selectinload(Order.items), selectinload(Order.customer))
        .order_by(Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = []
    for o in rows:
        it = OrderListItem.model_validate(o)
        it.is_overdue = is_overdue(o)
        items.append(it)
    return OrderPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/orders/{order_id}", response_model=OrderAdmin)
def get_order(order_id: int, db: Session = Depends(get_db)):
    return _admin_view(_get_order(db, order_id))


@router.post("/orders/{order_id}/status", response_model=OrderAdmin)
def set_status(
    order_id: int,
    body: StatusChangeIn,
    bg: BackgroundTasks,
    db: Session = Depends(get_db),
    me: StaffUser = Depends(require_admin),
):
    order = _get_order(db, order_id)
    apply_status(db, order, body.status, me, bg, body.comment)
    return _admin_view(order)


@router.post("/orders/{order_id}/pay", response_model=OrderAdmin)
def mark_paid(
    order_id: int, body: PaymentIn, db: Session = Depends(get_db), me: StaffUser = Depends(require_admin)
):
    order = _get_order(db, order_id)
    if order.status not in ACTIVE:
        raise HTTPException(409, "Yakunlangan yoki bekor qilingan buyurtmaga to'lov qabul qilinmaydi")
    if order.is_paid:
        raise HTTPException(409, "Buyurtma allaqachon to'langan")
    order.is_paid = True
    order.payment_method = body.method
    order.paid_at = datetime.now(timezone.utc)
    order.history.append(
        StatusHistory(
            from_status=order.status,
            to_status=order.status,
            comment=f"To'lov qabul qilindi ({'karta' if body.method.value == 'card' else 'naqd'})",
            changed_by_id=me.id,
            changed_by_name=me.full_name,
        )
    )
    db.commit()
    return _admin_view(order)


@router.post("/orders/{order_id}/refund", response_model=OrderAdmin)
def refund(order_id: int, db: Session = Depends(get_db), me: StaffUser = Depends(require_admin)):
    order = _get_order(db, order_id)
    if not order.is_paid:
        raise HTTPException(409, "Buyurtma to'lanmagan")
    if order.status == OrderStatus.COMPLETED:
        raise HTTPException(409, "Topshirilgan buyurtma uchun pul qaytarilmaydi")
    order.is_paid = False
    order.payment_method = None
    order.paid_at = None
    order.history.append(
        StatusHistory(
            from_status=order.status,
            to_status=order.status,
            comment="To'lov qaytarildi",
            changed_by_id=me.id,
            changed_by_name=me.full_name,
        )
    )
    db.commit()
    return _admin_view(order)


@router.post("/orders/{order_id}/notify", response_model=OrderAdmin)
def resend_ready(order_id: int, bg: BackgroundTasks, db: Session = Depends(get_db)):
    """'Tayyor' xabarini qayta yuborish (masalan, mijoz keyinroq botga ulangan bo'lsa)."""
    order = _get_order(db, order_id)
    if order.status != OrderStatus.READY:
        raise HTTPException(409, "Xabarni faqat «Tayyor» holatidagi buyurtma uchun qayta yuborish mumkin")
    n = telegram.queue_notification(db, order, "ready")
    db.commit()
    if n.state == "pending":
        bg.add_task(telegram.deliver, n.id)
    return _admin_view(order)


# ---------------- Statistika ----------------
@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    day_start = now.astimezone(TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)

    by_status = {s.value: 0 for s in OrderStatus}
    for st, cnt in db.execute(select(Order.status, func.count()).group_by(Order.status)):
        by_status[st.value] = cnt

    overdue = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.status.in_([OrderStatus.ACCEPTED, OrderStatus.IN_PROGRESS]), Order.promised_at < now)
    )
    today_orders = db.scalar(select(func.count()).select_from(Order).where(Order.created_at >= day_start))
    today_revenue = db.scalar(select(func.coalesce(func.sum(Order.total), 0)).where(Order.is_paid, Order.paid_at >= day_start))
    unpaid_ready = db.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(Order.status == OrderStatus.READY, ~Order.is_paid)
    )
    return StatsOut(
        by_status=by_status,
        active_orders=sum(by_status[s.value] for s in ACTIVE),
        overdue_orders=overdue or 0,
        today_orders=today_orders or 0,
        today_revenue=today_revenue or 0,
        unpaid_ready_total=unpaid_ready or 0,
    )


# ---------------- Narxlar ro'yxati ----------------
def _garment_out(g: GarmentType) -> GarmentOut:
    return GarmentOut(
        id=g.id,
        name=g.name,
        icon=g.icon,
        is_active=g.is_active,
        prices=[PriceOut(service_id=p.service_id, price=p.price) for p in g.prices],
    )


@router.get("/catalog")
def full_catalog(db: Session = Depends(get_db)):
    services = db.scalars(select(ServiceType).order_by(ServiceType.sort_order, ServiceType.id)).all()
    garments = db.scalars(
        select(GarmentType).options(selectinload(GarmentType.prices)).order_by(GarmentType.sort_order, GarmentType.id)
    ).all()
    return {
        "services": [ServiceOut.model_validate(s) for s in services],
        "garments": [_garment_out(g) for g in garments],
    }


@router.post("/garments", response_model=GarmentOut, status_code=201)
def create_garment(body: GarmentCreate, db: Session = Depends(get_db)):
    max_sort = db.scalar(select(func.coalesce(func.max(GarmentType.sort_order), 0)))
    g = GarmentType(name=body.name.strip(), icon=body.icon, sort_order=max_sort + 1)
    db.add(g)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, "Bunday nomli kiyim turi mavjud") from e
    return _garment_out(g)


@router.patch("/garments/{garment_id}", response_model=GarmentOut)
def update_garment(garment_id: int, body: GarmentUpdate, db: Session = Depends(get_db)):
    g = db.get(GarmentType, garment_id)
    if g is None:
        raise HTTPException(404, "Kiyim turi topilmadi")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(g, k, v.strip() if isinstance(v, str) else v)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, "Bunday nomli kiyim turi mavjud") from e
    return _garment_out(g)


@router.patch("/services/{service_id}", response_model=ServiceOut)
def update_service(service_id: int, body: ServiceUpdate, db: Session = Depends(get_db)):
    s = db.get(ServiceType, service_id)
    if s is None:
        raise HTTPException(404, "Xizmat topilmadi")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    return s


@router.put("/prices", response_model=GarmentOut)
def set_price(body: PriceSet, db: Session = Depends(get_db)):
    """Narx o'rnatish yoki (price=null) xizmatni bu kiyim uchun olib tashlash.
    Mavjud buyurtmalarga ta'sir qilmaydi — ularda narx qotirilgan."""
    g = db.get(GarmentType, body.garment_id)
    s = db.get(ServiceType, body.service_id)
    if g is None or s is None:
        raise HTTPException(404, "Kiyim turi yoki xizmat topilmadi")
    p = db.scalar(select(PriceItem).where(PriceItem.garment_id == g.id, PriceItem.service_id == s.id))
    if body.price is None:
        if p is not None:
            db.delete(p)
    elif p is None:
        db.add(PriceItem(garment_id=g.id, service_id=s.id, price=body.price))
    else:
        p.price = body.price
    db.commit()
    db.refresh(g)
    return _garment_out(g)


# ---------------- Xodimlar ----------------
@router.get("/staff", response_model=list[StaffOut])
def list_staff(db: Session = Depends(get_db)):
    return db.scalars(select(StaffUser).order_by(StaffUser.is_active.desc(), StaffUser.role, StaffUser.full_name)).all()


@router.post("/staff", response_model=StaffOut, status_code=201)
def create_staff(body: StaffCreate, db: Session = Depends(get_db)):
    if db.scalar(select(StaffUser.id).where(StaffUser.username == body.username)):
        raise HTTPException(409, "Bu login band")
    _check_telegram_free(db, body.telegram_id)
    u = StaffUser(
        username=body.username,
        full_name=body.full_name,
        role=body.role,
        password_hash=hash_password(body.password),
        telegram_id=body.telegram_id,
    )
    db.add(u)
    db.commit()
    return u


def _check_telegram_free(db: Session, telegram_id: int | None, except_id: int | None = None) -> None:
    if telegram_id is None:
        return
    other = db.scalar(select(StaffUser).where(StaffUser.telegram_id == telegram_id))
    if other is not None and other.id != except_id:
        raise HTTPException(409, f"Bu Telegram ID allaqachon {other.full_name} ga bog'langan")


def _active_admins(db: Session) -> int:
    return db.scalar(
        select(func.count()).select_from(StaffUser).where(StaffUser.role == StaffRole.ADMIN, StaffUser.is_active)
    ) or 0


@router.patch("/staff/{staff_id}", response_model=StaffOut)
def update_staff(
    staff_id: int, body: StaffUpdate, db: Session = Depends(get_db), me: StaffUser = Depends(require_admin)
):
    u = db.get(StaffUser, staff_id)
    if u is None:
        raise HTTPException(404, "Xodim topilmadi")

    loses_admin = u.role == StaffRole.ADMIN and u.is_active and (
        body.is_active is False or (body.role is not None and body.role != StaffRole.ADMIN)
    )
    if loses_admin:
        if u.id == me.id:
            raise HTTPException(409, "O'zingizni o'chira olmaysiz yoki admin huquqini olib tashlay olmaysiz")
        if _active_admins(db) <= 1:
            raise HTTPException(409, "Tizimda kamida bitta faol admin qolishi kerak")

    if body.full_name is not None:
        u.full_name = " ".join(body.full_name.split())
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.password:
        u.password_hash = hash_password(body.password)
    if "telegram_id" in body.model_fields_set:
        _check_telegram_free(db, body.telegram_id, u.id)
        u.telegram_id = body.telegram_id
    # Parol, rol yoki faollik o'zgarsa — eski sessiyalar yopiladi (o'zimizdan tashqari)
    if (body.password or body.role is not None or body.is_active is False) and u.id != me.id:
        drop_all_sessions(db, u.id)
    db.commit()
    return u
