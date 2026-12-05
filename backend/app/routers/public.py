from html import escape

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import receipt, telegram
from ..config import get_settings
from ..database import get_db
from ..models import Customer, GarmentType, Order, OrderItem, OrderStatus, ServiceType, StatusHistory
from ..pricing import PricingError, calculate
from ..registration import PhoneLimitError, register_phone
from ..schemas import (
    CatalogOut,
    GarmentOut,
    OrderCreate,
    OrderPublic,
    PriceOut,
    QuoteIn,
    QuoteOut,
    ServiceOut,
    normalize_phone,
)

router = APIRouter(prefix="/api", tags=["public"])


@router.get("/catalog", response_model=CatalogOut)
def catalog(db: Session = Depends(get_db)):
    s = get_settings()
    services = db.scalars(
        select(ServiceType).where(ServiceType.is_active).order_by(ServiceType.sort_order, ServiceType.id)
    ).all()
    active_ids = {sv.id for sv in services}
    garments = db.scalars(
        select(GarmentType)
        .options(selectinload(GarmentType.prices))
        .where(GarmentType.is_active)
        .order_by(GarmentType.sort_order, GarmentType.id)
    ).all()

    out = []
    for g in garments:
        prices = [PriceOut(service_id=p.service_id, price=p.price) for p in g.prices if p.service_id in active_ids]
        if prices:  # Hech qanday xizmati yo'q kiyimni ko'rsatmaymiz
            out.append(GarmentOut(id=g.id, name=g.name, icon=g.icon, is_active=True, prices=prices))

    return CatalogOut(
        services=[ServiceOut.model_validate(sv) for sv in services],
        garments=out,
        express_multiplier=s.express_multiplier,
        courier_fee=s.courier_fee,
        free_courier_from=s.free_courier_from,
    )


@router.get("/config")
def public_config():
    """Frontend uchun ochiq sozlamalar: QR koddagi havola shu manzilga olib boradi."""
    return {"public_url": get_settings().webapp_url}


@router.post("/quote", response_model=QuoteOut)
def quote(body: QuoteIn, db: Session = Depends(get_db)):
    try:
        return calculate(db, body.items, body.is_express, body.delivery_type)
    except PricingError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/orders", response_model=OrderPublic, status_code=201)
def create_order(
    body: OrderCreate,
    bg: BackgroundTasks,
    db: Session = Depends(get_db),
    x_telegram_init_data: str = Header(default=""),
):
    try:
        q = calculate(db, body.items, body.is_express, body.delivery_type)
    except PricingError as e:
        raise HTTPException(422, str(e)) from e

    # Telegram Mini App ichidan ochilgan bo'lsa — xabar shu foydalanuvchiga boradi.
    # Bitta Telegram ID ko'pi bilan MAX_PHONES_PER_TELEGRAM ta raqam ishlata oladi.
    tg_user = telegram.verify_init_data(x_telegram_init_data)
    tg_id = tg_user.get("id") if tg_user else None
    if tg_id:
        try:
            register_phone(db, tg_id, body.phone)
        except PhoneLimitError as e:
            raise HTTPException(403, str(e)) from e

    customer = db.scalar(select(Customer).where(Customer.phone == body.phone))
    if customer is None:
        customer = Customer(phone=body.phone, name=body.customer_name)
        db.add(customer)
    else:
        customer.name = body.customer_name

    order = Order(
        customer=customer,
        status=OrderStatus.ACCEPTED,
        is_express=body.is_express,
        delivery_type=body.delivery_type,
        address=body.address,
        latitude=body.latitude,
        longitude=body.longitude,
        note=body.note,
        items_total=q.items_total,
        express_fee=q.express_fee,
        delivery_fee=q.delivery_fee,
        total=q.total,
        promised_at=q.promised_at,
    )
    if tg_id:
        order.telegram_chat_id = tg_id

    for ln in q.lines:
        order.items.append(
            OrderItem(
                garment_id=ln.garment_id,
                service_id=ln.service_id,
                garment_name=ln.garment_name,
                service_name=ln.service_name,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
            )
        )
    order.history.append(StatusHistory(from_status=None, to_status=OrderStatus.ACCEPTED, comment="Buyurtma yaratildi"))
    db.add(order)
    db.flush()
    order.code = f"LS-{order.id:05d}"

    n = telegram.queue_notification(db, order, "created")
    db.commit()
    if n.state == "pending":
        bg.add_task(telegram.deliver, n.id)
    bg.add_task(telegram.notify_staff_new_order, order.id)
    return order


def _find_order(db: Session, code: str, phone: str) -> tuple[Order, str]:
    """Buyurtmani faqat kod + telefon raqam bilan ko'rish mumkin (begona buyurtmani ko'rib bo'lmaydi)."""
    try:
        phone = normalize_phone(phone)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    order = db.scalar(
        select(Order).join(Customer).where(Order.code == code.strip().upper(), Customer.phone == phone)
    )
    if order is None:
        raise HTTPException(404, "Buyurtma topilmadi. Kod va telefon raqamni tekshiring.")
    return order, phone


@router.get("/orders/track", response_model=OrderPublic)
def track(code: str = Query(min_length=3), phone: str = Query(min_length=9), db: Session = Depends(get_db)):
    return _find_order(db, code, phone)[0]


_NO_INDEX = {"X-Robots-Tag": "noindex", "Cache-Control": "private, no-store"}


@router.get("/receipt/{code}", response_class=HTMLResponse)
def receipt_page(code: str, phone: str = Query(min_length=9), db: Session = Depends(get_db)):
    """QR kod shu sahifaga olib boradi: faqat chek va PDF tugmasi."""
    try:
        order, phone = _find_order(db, code, phone)
    except HTTPException as e:
        msg = escape(str(e.detail))
        return HTMLResponse(
            f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Chek topilmadi</title><body style="font:16px system-ui;padding:40px 16px;text-align:center">{msg}</body>',
            status_code=e.status_code,
            headers=_NO_INDEX,
        )
    return HTMLResponse(receipt.render_html(order, phone), headers=_NO_INDEX)


@router.get("/receipt/{code}/pdf")
def receipt_pdf(code: str, phone: str = Query(min_length=9), db: Session = Depends(get_db)):
    order, _ = _find_order(db, code, phone)
    return Response(
        receipt.render_pdf(order),
        media_type="application/pdf",
        headers={**_NO_INDEX, "Content-Disposition": f'attachment; filename="chek-{order.code}.pdf"'},
    )
