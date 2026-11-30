"""Narx hisoblash — yagona manba. Frontend faqat ko'rsatadi, hisob doim shu yerda."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .config import get_settings
from .models import DeliveryType, PriceItem
from .schemas import OrderItemIn, QuoteLine, QuoteOut


class PricingError(ValueError):
    pass


@dataclass
class _Line:
    garment_id: int
    service_id: int
    quantity: int


def round_sum(value: float) -> int:
    """So'mni 100 ga yaxlitlash (tiyin yo'q)."""
    return int(round(value / 100.0) * 100)


def _merge(items: list[OrderItemIn]) -> list[_Line]:
    merged: dict[tuple[int, int], int] = {}
    for it in items:
        key = (it.garment_id, it.service_id)
        merged[key] = merged.get(key, 0) + it.quantity
    return [_Line(g, s, q) for (g, s), q in merged.items()]


TASHKENT = timezone(timedelta(hours=5))


def _promised(hours: int, now: datetime) -> datetime:
    """Tayyor bo'lish vaqti: keyingi to'liq soatga yaxlitlanadi va ish vaqtiga suriladi
    (tungi 03:00 ga va'da bermaymiz — ertalab ochilish vaqtiga o'tkazamiz)."""
    s = get_settings()
    t = (now + timedelta(hours=hours)).astimezone(TASHKENT)
    if t.minute or t.second or t.microsecond:
        t = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    opening = t.replace(hour=s.work_start_hour)
    if t.hour < s.work_start_hour:
        t = opening
    elif t.hour > s.work_end_hour:
        t = opening + timedelta(days=1)
    return t.astimezone(timezone.utc)


def calculate(
    db: Session,
    items: list[OrderItemIn],
    is_express: bool,
    delivery_type: DeliveryType,
    now: datetime | None = None,
) -> QuoteOut:
    s = get_settings()
    now = now or datetime.now(timezone.utc)
    lines = _merge(items)

    if not lines:
        raise PricingError("Kamida bitta kiyim qo'shing")
    if len(lines) > s.max_lines_per_order:
        raise PricingError(f"Bitta buyurtmada {s.max_lines_per_order} tadan ortiq pozitsiya bo'lmaydi")

    keys = {(ln.garment_id, ln.service_id) for ln in lines}
    rows = db.scalars(
        select(PriceItem)
        .options(joinedload(PriceItem.garment), joinedload(PriceItem.service))
        .where(PriceItem.garment_id.in_({k[0] for k in keys}))
        .where(PriceItem.service_id.in_({k[1] for k in keys}))
    ).all()
    price_map = {(p.garment_id, p.service_id): p for p in rows}

    out: list[QuoteLine] = []
    max_hours = 0
    for ln in lines:
        p = price_map.get((ln.garment_id, ln.service_id))
        if p is None:
            raise PricingError("Tanlangan kiyim uchun bu xizmat mavjud emas")
        if not p.garment.is_active or not p.service.is_active:
            raise PricingError(f"«{p.garment.name} — {p.service.name}» hozircha qabul qilinmaydi")
        if ln.quantity > s.max_qty_per_line:
            raise PricingError(f"«{p.garment.name}» soni {s.max_qty_per_line} tadan oshmasin")
        out.append(
            QuoteLine(
                garment_id=ln.garment_id,
                service_id=ln.service_id,
                garment_name=p.garment.name,
                service_name=p.service.name,
                quantity=ln.quantity,
                unit_price=p.price,
                line_total=p.price * ln.quantity,
            )
        )
        max_hours = max(max_hours, p.service.turnaround_hours)

    # Ekranda doim bir xil tartib: kiyim, keyin xizmat
    out.sort(key=lambda x: (x.garment_name, x.service_name))

    items_total = sum(x.line_total for x in out)
    express_fee = round_sum(items_total * (s.express_multiplier - 1)) if is_express else 0
    subtotal = items_total + express_fee

    delivery_fee = 0
    if delivery_type == DeliveryType.COURIER and subtotal < s.free_courier_from:
        delivery_fee = s.courier_fee

    hours = max(1, math.ceil(max_hours / 2)) if is_express else max_hours

    return QuoteOut(
        lines=out,
        total_pieces=sum(x.quantity for x in out),
        items_total=items_total,
        express_fee=express_fee,
        delivery_fee=delivery_fee,
        total=subtotal + delivery_fee,
        promised_at=_promised(hours, now),
        turnaround_hours=hours,
    )
