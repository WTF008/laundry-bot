"""Boshlang'ich narxlar ro'yxati. Faqat bo'sh bazaga yoziladi."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import GarmentType, PriceItem, ServiceType

SERVICES = [
    # code, nomi, soat
    ("wash", "Yuvish", 24),
    ("wash_iron", "Yuvish + dazmol", 36),
    ("iron", "Dazmollash", 12),
    ("dry_clean", "Kimyoviy tozalash", 72),
]

# kiyim, ikon, {xizmat: narx}. Mantiqsiz juftliklar yo'q (masalan, ko'rpa dazmollanmaydi).
GARMENTS = [
    ("Ko'ylak", "👔", {"wash": 12_000, "wash_iron": 18_000, "iron": 8_000, "dry_clean": 30_000}),
    ("Futbolka", "👕", {"wash": 8_000, "wash_iron": 12_000, "iron": 5_000}),
    ("Shim", "👖", {"wash": 15_000, "wash_iron": 22_000, "iron": 10_000, "dry_clean": 35_000}),
    ("Jinsi", "👖", {"wash": 15_000, "wash_iron": 20_000}),
    ("Ko'ylak (ayollar)", "👗", {"wash": 18_000, "wash_iron": 28_000, "iron": 12_000, "dry_clean": 45_000}),
    ("Kostyum (2 qism)", "🤵", {"iron": 25_000, "dry_clean": 90_000}),
    ("Pidjak", "🧥", {"iron": 15_000, "dry_clean": 60_000}),
    ("Palto", "🧥", {"dry_clean": 120_000}),
    ("Kurtka", "🧥", {"wash": 50_000, "dry_clean": 90_000}),
    ("Sviter", "🧶", {"wash": 20_000, "dry_clean": 40_000}),
    ("Ko'rpa", "🛏️", {"wash": 60_000, "dry_clean": 110_000}),
    ("Choyshab to'plami", "🛏️", {"wash": 35_000, "wash_iron": 50_000}),
    ("Parda (1 m)", "🪟", {"wash": 15_000, "wash_iron": 22_000, "dry_clean": 30_000}),
    ("Sochiq", "🧺", {"wash": 7_000}),
]


def seed(db: Session) -> None:
    if db.scalar(select(ServiceType.id).limit(1)) is not None:
        return
    services = {}
    for i, (code, name, hours) in enumerate(SERVICES):
        s = ServiceType(code=code, name=name, turnaround_hours=hours, sort_order=i)
        db.add(s)
        services[code] = s
    for i, (name, icon, prices) in enumerate(GARMENTS):
        g = GarmentType(name=name, icon=icon, sort_order=i)
        db.add(g)
        for code, price in prices.items():
            db.add(PriceItem(garment=g, service=services[code], price=price))
    db.commit()
