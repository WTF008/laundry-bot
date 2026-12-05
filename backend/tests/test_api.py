import hashlib
import hmac
import json
import os
import time
from urllib.parse import urlencode

os.environ["DATABASE_URL"] = "sqlite:///./test_laundry.db"
os.environ["ADMIN_USERNAME"] = "boss"
os.environ["ADMIN_PASSWORD"] = "boss-pass"
os.environ["TELEGRAM_BOT_TOKEN"] = "123:TEST"
os.environ["TELEGRAM_WEBHOOK_SECRET"] = "hook"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, telegram  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

ADMIN: dict[str, str] = {}
SENT: list[tuple[int, str]] = []


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    Base.metadata.drop_all(engine)
    SENT.clear()
    monkeypatch.setattr(telegram, "send_message", lambda chat_id, text, reply_markup=None: SENT.append((chat_id, text)))
    auth._fails.clear()
    with TestClient(app) as c:
        tok = c.post("/api/auth/login", json={"username": "boss", "password": "boss-pass"}).json()["token"]
        ADMIN["Authorization"] = f"Bearer {tok}"
        yield c
    Base.metadata.drop_all(engine)


@pytest.fixture
def client(fresh_db):
    return fresh_db


def ids(client):
    cat = client.get("/api/catalog").json()
    svc = {s["code"]: s["id"] for s in cat["services"]}
    g = {x["name"]: x["id"] for x in cat["garments"]}
    return svc, g


def make_order(client, **over):
    svc, g = ids(client)
    body = {
        "customer_name": "Ali Valiyev",
        "phone": "90 123 45 67",
        "items": [
            {"garment_id": g["Ko'ylak"], "service_id": svc["wash_iron"], "quantity": 3},
            {"garment_id": g["Shim"], "service_id": svc["wash"], "quantity": 2},
        ],
    }
    body.update(over)
    return client.post("/api/orders", json=body)


# ---------------- Narx ----------------
def test_quote_basic(client):
    svc, g = ids(client)
    r = client.post(
        "/api/quote",
        json={"items": [{"garment_id": g["Ko'ylak"], "service_id": svc["wash_iron"], "quantity": 3}]},
    )
    assert r.status_code == 200
    q = r.json()
    assert q["items_total"] == 54_000
    assert q["total"] == 54_000
    assert q["turnaround_hours"] == 36


def test_quote_merges_duplicate_lines(client):
    svc, g = ids(client)
    item = {"garment_id": g["Sochiq"], "service_id": svc["wash"], "quantity": 2}
    q = client.post("/api/quote", json={"items": [item, item]}).json()
    assert len(q["lines"]) == 1 and q["lines"][0]["quantity"] == 4


def test_express_and_courier(client):
    svc, g = ids(client)
    items = [{"garment_id": g["Ko'ylak"], "service_id": svc["wash"], "quantity": 2}]  # 24 000
    q = client.post("/api/quote", json={"items": items, "is_express": True, "delivery_type": "courier"}).json()
    assert q["express_fee"] == 12_000
    assert q["delivery_fee"] == 15_000
    assert q["total"] == 51_000
    assert q["turnaround_hours"] == 12


def test_free_courier_above_threshold(client):
    svc, g = ids(client)
    items = [{"garment_id": g["Palto"], "service_id": svc["dry_clean"], "quantity": 2}]  # 240 000
    q = client.post("/api/quote", json={"items": items, "delivery_type": "courier"}).json()
    assert q["delivery_fee"] == 0


def test_unsupported_service_rejected(client):
    svc, g = ids(client)
    # Paltoni oddiy yuvib bo'lmaydi
    r = client.post("/api/quote", json={"items": [{"garment_id": g["Palto"], "service_id": svc["wash"], "quantity": 1}]})
    assert r.status_code == 422


def test_invalid_quantity_and_empty(client):
    svc, g = ids(client)
    assert client.post("/api/quote", json={"items": []}).status_code == 422
    bad = {"garment_id": g["Shim"], "service_id": svc["wash"], "quantity": 0}
    assert client.post("/api/quote", json={"items": [bad]}).status_code == 422
    big = {"garment_id": g["Shim"], "service_id": svc["wash"], "quantity": 101}
    assert client.post("/api/quote", json={"items": [big]}).status_code == 422


def test_client_cannot_set_price(client):
    r = make_order(client, total=1, items_total=1)
    assert r.status_code == 201
    assert r.json()["total"] == 84_000  # 3*18000 + 2*15000


# ---------------- Buyurtma ----------------
def test_create_and_track(client):
    o = make_order(client).json()
    assert o["code"] == "LS-00001"
    assert o["status"] == "accepted"
    assert o["total_pieces"] == 5
    r = client.get("/api/orders/track", params={"code": "ls-00001", "phone": "+998901234567"})
    assert r.status_code == 200
    assert client.get("/api/orders/track", params={"code": "LS-00001", "phone": "+998911111111"}).status_code == 404


def test_phone_validation(client):
    assert make_order(client, phone="12345").status_code == 422


def test_courier_requires_address(client):
    loc = {"latitude": 41.2995, "longitude": 69.2401}
    assert make_order(client, delivery_type="courier").status_code == 422
    # Manzil bor, lokatsiya yo'q — rad etiladi
    assert make_order(client, delivery_type="courier", address="Chilonzor 5").status_code == 422
    # Lokatsiya bor, manzil yo'q — rad etiladi
    assert make_order(client, delivery_type="courier", **loc).status_code == 422
    # Faqat kenglik — rad etiladi
    assert make_order(client, delivery_type="courier", address="Chilonzor 5", latitude=41.3).status_code == 422
    r = make_order(client, delivery_type="courier", address="Chilonzor 5", **loc)
    assert r.status_code == 201
    assert (r.json()["latitude"], r.json()["longitude"]) == (41.2995, 69.2401)


def test_pickup_drops_location(client):
    r = make_order(client, address="Chilonzor 5", latitude=41.3, longitude=69.2)
    assert r.status_code == 201
    assert r.json()["address"] is None and r.json()["latitude"] is None


def test_price_change_does_not_affect_existing_order(client):
    o = make_order(client).json()
    svc, g = ids(client)
    client.put("/api/admin/prices", headers=ADMIN, json={"garment_id": g["Ko'ylak"], "service_id": svc["wash_iron"], "price": 99_000})
    r = client.get("/api/orders/track", params={"code": o["code"], "phone": "901234567"}).json()
    assert r["total"] == 84_000


# ---------------- Holatlar ----------------
def _status(client, oid, status):
    return client.post(f"/api/admin/orders/{oid}/status", headers=ADMIN, json={"status": status})


def test_admin_requires_token(client):
    assert client.get("/api/admin/orders").status_code == 401
    assert client.get("/api/admin/orders", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "boss", "password": "xato"}).status_code == 401


def test_full_lifecycle(client):
    make_order(client)
    oid = 1
    assert _status(client, oid, "ready").status_code == 409  # bosqichni sakrab bo'lmaydi
    r = _status(client, oid, "in_progress").json()
    assert r["allowed_transitions"] == ["ready", "cancelled"]
    assert _status(client, oid, "ready").status_code == 200
    assert _status(client, oid, "cancelled").status_code == 409  # tayyorni bekor qilib bo'lmaydi
    assert _status(client, oid, "completed").status_code == 409  # to'lanmagan
    assert client.post(f"/api/admin/orders/{oid}/pay", headers=ADMIN, json={"method": "cash"}).status_code == 200
    assert client.post(f"/api/admin/orders/{oid}/pay", headers=ADMIN, json={"method": "cash"}).status_code == 409
    r = _status(client, oid, "completed").json()
    assert r["status"] == "completed" and r["allowed_transitions"] == []
    assert r["completed_at"] is not None


def test_paid_order_cancel_needs_refund(client):
    make_order(client)
    client.post("/api/admin/orders/1/pay", headers=ADMIN, json={"method": "card"})
    assert _status(client, 1, "cancelled").status_code == 409
    assert client.post("/api/admin/orders/1/refund", headers=ADMIN).status_code == 200
    assert _status(client, 1, "cancelled").status_code == 200
    assert client.post("/api/admin/orders/1/pay", headers=ADMIN, json={"method": "card"}).status_code == 409


# ---------------- Telegram ----------------
def _contact_update(chat_id, user_id, phone):
    return {
        "update_id": 1,
        "message": {
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": user_id, "first_name": "Ali"},
            "contact": {"phone_number": phone, "user_id": user_id},
        },
    }


def test_ready_notification_after_bot_link(client):
    # Mijoz botga o'z raqamini ulaydi
    client.post("/api/telegram/webhook/hook", json=_contact_update(555, 555, "998901234567"))
    assert "ulandi" in SENT[-1][1]
    SENT.clear()

    o = make_order(client).json()
    assert o["telegram_linked"] is True
    assert SENT and SENT[-1][0] == 555 and "qabul qilindi" in SENT[-1][1]

    _status(client, 1, "in_progress")
    _status(client, 1, "ready")
    assert "tayyor" in SENT[-1][1]
    detail = client.get("/api/admin/orders/1", headers=ADMIN).json()
    assert [n["kind"] for n in detail["notifications"]] == ["created", "ready"]
    assert all(n["state"] == "sent" for n in detail["notifications"])


def test_cannot_link_foreign_contact(client):
    client.post("/api/telegram/webhook/hook", json=_contact_update(555, 555, "998901234567") | {})
    upd = _contact_update(777, 777, "998901234567")
    upd["message"]["contact"]["user_id"] = 999  # boshqaning kontakti
    client.post("/api/telegram/webhook/hook", json=upd)
    assert "faqat o'zingizning" in SENT[-1][1]


def test_notification_skipped_without_telegram(client):
    make_order(client)
    _status(client, 1, "in_progress")
    _status(client, 1, "ready")
    d = client.get("/api/admin/orders/1", headers=ADMIN).json()
    assert {n["state"] for n in d["notifications"]} == {"skipped"}
    assert SENT == []


def test_status_command_hides_foreign_orders(client):
    make_order(client)
    client.post("/api/telegram/webhook/hook", json=_contact_update(888, 888, "998935555555"))
    client.post(
        "/api/telegram/webhook/hook",
        json={"update_id": 2, "message": {"chat": {"id": 888, "type": "private"}, "from": {"id": 888}, "text": "/status LS-00001"}},
    )
    assert "topilmadi" in SENT[-1][1]


def test_webhook_wrong_secret(client):
    assert client.post("/api/telegram/webhook/bad", json={}).status_code == 404


def test_miniapp_init_data_links_order(client):
    user = json.dumps({"id": 4242, "first_name": "Ali"})
    data = {"auth_date": str(int(time.time())), "user": user, "query_id": "x"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", b"123:TEST", hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    svc, g = ids(client)
    r = client.post(
        "/api/orders",
        headers={"X-Telegram-Init-Data": urlencode(data)},
        json={
            "customer_name": "Ali",
            "phone": "+998901234567",
            "items": [{"garment_id": g["Sochiq"], "service_id": svc["wash"], "quantity": 1}],
        },
    )
    assert r.json()["telegram_linked"] is True
    assert SENT[-1][0] == 4242

    # Soxta imzo — bog'lanmaydi
    data["hash"] = "0" * 64
    r = client.post(
        "/api/orders",
        headers={"X-Telegram-Init-Data": urlencode(data)},
        json={
            "customer_name": "Vali",
            "phone": "+998907777777",
            "items": [{"garment_id": g["Sochiq"], "service_id": svc["wash"], "quantity": 1}],
        },
    )
    assert r.json()["telegram_linked"] is False


# ---------------- Admin ----------------
def test_stats_and_search(client):
    make_order(client)
    make_order(client, phone="+998935554433", customer_name="Malika")
    s = client.get("/api/admin/stats", headers=ADMIN).json()
    assert s["active_orders"] == 2 and s["today_orders"] == 2
    r = client.get("/api/admin/orders", headers=ADMIN, params={"q": "Malika"}).json()
    assert r["total"] == 1
    r = client.get("/api/admin/orders", headers=ADMIN, params={"q": "5554433"}).json()
    assert r["total"] == 1


def test_disable_garment_hides_from_catalog(client):
    svc, g = ids(client)
    client.patch(f"/api/admin/garments/{g['Sochiq']}", headers=ADMIN, json={"is_active": False})
    names = [x["name"] for x in client.get("/api/catalog").json()["garments"]]
    assert "Sochiq" not in names
    r = client.post("/api/quote", json={"items": [{"garment_id": g["Sochiq"], "service_id": svc["wash"], "quantity": 1}]})
    assert r.status_code == 422


def test_promised_time_within_working_hours():
    from datetime import datetime, timezone
    from app.pricing import _promised, TASHKENT
    # Toshkent 09:27 + 18 soat = 03:27 -> ertasi 09:00
    now = datetime(2026, 11, 28, 4, 27, tzinfo=timezone.utc)
    t = _promised(18, now).astimezone(TASHKENT)
    assert (t.day, t.hour, t.minute) == (29, 9, 0)
    # 10:00 + 6 soat = 16:00 -> o'zgarmaydi
    t = _promised(6, datetime(2026, 11, 28, 5, 0, tzinfo=timezone.utc)).astimezone(TASHKENT)
    assert (t.day, t.hour) == (28, 16)
    # 19:30 + 1 soat = 20:30 -> 21:00 -> ertasi 09:00
    t = _promised(1, datetime(2026, 11, 28, 14, 30, tzinfo=timezone.utc)).astimezone(TASHKENT)
    assert (t.day, t.hour) == (29, 9)


# ---------------- Rollar ----------------
def _washer(client, username="karim", password="yuvuvchi1"):
    r = client.post(
        "/api/admin/staff",
        headers=ADMIN,
        json={"username": username, "full_name": "Karim Yuvuvchi", "role": "washer", "password": password},
    )
    assert r.status_code == 201, r.text
    tok = client.post("/api/auth/login", json={"username": username, "password": password}).json()["token"]
    return r.json()["id"], {"Authorization": f"Bearer {tok}"}


def test_washer_permissions(client):
    _, W = _washer(client)
    make_order(client)
    # Admin bo'limiga kira olmaydi
    assert client.get("/api/admin/orders", headers=W).status_code == 403
    assert client.get("/api/admin/stats", headers=W).status_code == 403
    assert client.put("/api/admin/prices", headers=W, json={"garment_id": 1, "service_id": 1, "price": 1000}).status_code == 403
    assert client.post("/api/admin/orders/1/pay", headers=W, json={"method": "cash"}).status_code == 403

    board = client.get("/api/washer/board", headers=W).json()
    assert len(board["queue"]) == 1
    card = board["queue"][0]
    # Pul va telefon ko'rinmaydi
    assert "total" not in card and "customer" not in card and "phone" not in str(card)
    assert card["allowed_transitions"] == ["in_progress"]

    assert client.post("/api/washer/orders/1/status", headers=W, json={"status": "ready"}).status_code == 409
    assert client.post("/api/washer/orders/1/status", headers=W, json={"status": "cancelled"}).status_code == 403
    assert client.post("/api/washer/orders/1/status", headers=W, json={"status": "in_progress"}).status_code == 200
    r = client.post("/api/washer/orders/1/status", headers=W, json={"status": "ready"})
    assert r.status_code == 200 and r.json()["allowed_transitions"] == []
    assert client.post("/api/washer/orders/1/status", headers=W, json={"status": "completed"}).status_code == 403

    board = client.get("/api/washer/board", headers=W).json()
    assert len(board["ready_today"]) == 1 and not board["queue"] and not board["in_progress"]

    # Tarixda kim o'zgartirgani yozilgan
    d = client.get("/api/admin/orders/1", headers=ADMIN).json()
    assert [h["changed_by_name"] for h in d["history"]][-2:] == ["Karim Yuvuvchi", "Karim Yuvuvchi"]
    assert d["notifications"][-1]["kind"] == "ready"


def test_washer_express_first(client):
    _, W = _washer(client)
    make_order(client)
    make_order(client, is_express=True)
    q = client.get("/api/washer/board", headers=W).json()["queue"]
    assert q[0]["is_express"] is True


def test_deactivated_staff_loses_access(client):
    sid, W = _washer(client)
    assert client.get("/api/washer/board", headers=W).status_code == 200
    client.patch(f"/api/admin/staff/{sid}", headers=ADMIN, json={"is_active": False})
    assert client.get("/api/washer/board", headers=W).status_code == 401
    r = client.post("/api/auth/login", json={"username": "karim", "password": "yuvuvchi1"})
    assert r.status_code == 403


def test_last_admin_protected(client):
    me = client.get("/api/auth/me", headers=ADMIN).json()
    r = client.patch(f"/api/admin/staff/{me['id']}", headers=ADMIN, json={"is_active": False})
    assert r.status_code == 409
    r = client.patch(f"/api/admin/staff/{me['id']}", headers=ADMIN, json={"role": "washer"})
    assert r.status_code == 409


def test_duplicate_username_and_validation(client):
    _washer(client)
    r = client.post("/api/admin/staff", headers=ADMIN, json={"username": "karim", "full_name": "X Y", "password": "123456"})
    assert r.status_code == 409
    r = client.post("/api/admin/staff", headers=ADMIN, json={"username": "a b", "full_name": "X Y", "password": "123456"})
    assert r.status_code == 422
    r = client.post("/api/admin/staff", headers=ADMIN, json={"username": "nodir", "full_name": "X Y", "password": "123"})
    assert r.status_code == 422


def test_login_lockout(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "boss", "password": "xato"})
    r = client.post("/api/auth/login", json={"username": "boss", "password": "boss-pass"})
    assert r.status_code == 429


def test_password_change_and_logout(client):
    sid, W = _washer(client)
    assert client.post("/api/auth/password", headers=W, json={"old_password": "xato", "new_password": "yangi123"}).status_code == 400
    assert client.post("/api/auth/password", headers=W, json={"old_password": "yuvuvchi1", "new_password": "yangi123"}).status_code == 204
    assert client.get("/api/auth/me", headers=W).status_code == 401
    tok = client.post("/api/auth/login", json={"username": "karim", "password": "yangi123"}).json()["token"]
    H = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/auth/me", headers=H).json()["role"] == "washer"
    client.post("/api/auth/logout", headers=H)
    assert client.get("/api/auth/me", headers=H).status_code == 401


def test_receipt_page_and_pdf(client):
    o = make_order(client, delivery_type="courier", address="Chilonzor 5", latitude=41.3, longitude=69.2).json()
    code = o["code"]
    page = client.get(f"/api/receipt/{code}", params={"phone": "998901234567"})
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert code in page.text and "PDF yuklab olish" in page.text and "Chilonzor 5" in page.text

    pdf = client.get(f"/api/receipt/{code}/pdf", params={"phone": "+998 90 123 45 67"})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF") and f"chek-{code}.pdf" in pdf.headers["content-disposition"]

    # Boshqa telefon bilan chekni ko'rib bo'lmaydi
    assert client.get(f"/api/receipt/{code}", params={"phone": "+998911111111"}).status_code == 404
    assert client.get(f"/api/receipt/{code}/pdf", params={"phone": "+998911111111"}).status_code == 404


def _staff(client, username, role, full_name="Sardor Kuryer", password="kuryer123"):
    r = client.post(
        "/api/admin/staff",
        headers=ADMIN,
        json={"username": username, "full_name": full_name, "role": role, "password": password},
    )
    assert r.status_code == 201, r.text
    tok = client.post("/api/auth/login", json={"username": username, "password": password}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


COURIER_ORDER = {"delivery_type": "courier", "address": "Chilonzor 5, 12-uy", "latitude": 41.29, "longitude": 69.2}


def test_courier_full_flow(client):
    K = _staff(client, "sardor", "courier")
    W = _staff(client, "karim", "washer", "Karim Yuvuvchi")
    oid = 1
    assert make_order(client, **COURIER_ORDER).status_code == 201
    make_order(client)  # oddiy (pickup) buyurtma kuryerga ko'rinmaydi

    board = client.get("/api/courier/board", headers=K).json()
    assert [o["code"] for o in board["pickups"]] == ["LS-00001"]
    card = board["pickups"][0]
    # Kuryer manzil, telefon, xarita nuqtasi va summani ko'radi
    assert card["address"] == "Chilonzor 5, 12-uy" and card["customer"]["phone"] == "+998901234567"
    assert card["latitude"] == 41.29 and card["total"] > 0

    # Olib kelinmaguncha kir yuvuvchi navbatida yo'q va boshlay olmaydi
    queue = client.get("/api/washer/board", headers=W).json()["queue"]
    assert [o["code"] for o in queue] == ["LS-00002"]
    assert client.post(f"/api/washer/orders/{oid}/status", headers=W, json={"status": "in_progress"}).status_code == 409

    assert client.post(f"/api/courier/orders/{oid}/picked-up", headers=K).status_code == 200
    assert client.post(f"/api/courier/orders/{oid}/picked-up", headers=K).status_code == 409
    assert "LS-00001" in [o["code"] for o in client.get("/api/washer/board", headers=W).json()["queue"]]

    # Tayyor bo'lmaguncha yo'lga chiqib bo'lmaydi
    assert client.post(f"/api/courier/orders/{oid}/start", headers=K).status_code == 409
    for s in ("in_progress", "ready"):
        assert client.post(f"/api/washer/orders/{oid}/status", headers=W, json={"status": s}).status_code == 200
    assert [o["code"] for o in client.get("/api/courier/board", headers=K).json()["deliveries"]] == ["LS-00001"]

    # Yo'lga chiqmasdan topshirib bo'lmaydi
    assert client.post(f"/api/courier/orders/{oid}/deliver", headers=K, json={"method": "cash"}).status_code == 409
    r = client.post(f"/api/courier/orders/{oid}/start", headers=K)
    assert r.status_code == 200 and r.json()["courier_name"] == "Sardor Kuryer"
    assert client.post(f"/api/courier/orders/{oid}/start", headers=K).status_code == 409

    # Boshqa kuryer birovning buyurtmasini topshira olmaydi
    K2 = _staff(client, "jasur", "courier", "Jasur Kuryer")
    assert client.post(f"/api/courier/orders/{oid}/deliver", headers=K2, json={"method": "cash"}).status_code == 409

    # To'lanmagan — usulsiz topshirib bo'lmaydi
    assert client.post(f"/api/courier/orders/{oid}/deliver", headers=K, json={}).status_code == 422
    r = client.post(f"/api/courier/orders/{oid}/deliver", headers=K, json={"method": "cash"})
    assert r.status_code == 200
    o = r.json()
    assert o["status"] == "completed" and o["is_paid"]
    assert o["collected_amount"] == o["total"] and o["payment_method"] == "cash"
    board = client.get("/api/courier/board", headers=K).json()
    assert [x["code"] for x in board["done_today"]] == ["LS-00001"] and not board["on_the_way"]

    adm = client.get(f"/api/admin/orders/{oid}", headers=ADMIN).json()
    assert adm["payment_method"] == "cash" and adm["courier_name"] == "Sardor Kuryer" and adm["picked_up_at"]
    assert adm["history"][-1]["changed_by_name"] == "Sardor Kuryer"


def test_courier_return_and_permissions(client):
    K = _staff(client, "sardor", "courier")
    make_order(client, **COURIER_ORDER)
    client.post("/api/courier/orders/1/picked-up", headers=K)
    for s in ("in_progress", "ready"):
        client.post("/api/admin/orders/1/status", headers=ADMIN, json={"status": s})
    client.post("/api/courier/orders/1/start", headers=K)
    r = client.post("/api/courier/orders/1/return", headers=K)
    assert r.status_code == 200 and r.json()["out_for_delivery_at"] is None
    assert len(client.get("/api/courier/board", headers=K).json()["deliveries"]) == 1

    # Kuryer admin va kir yuvuvchi bo'limlariga kira olmaydi
    assert client.get("/api/admin/orders", headers=K).status_code == 403
    assert client.get("/api/washer/board", headers=K).status_code == 403
    # Pickup buyurtma kuryer uchun mavjud emas
    make_order(client)
    assert client.post("/api/courier/orders/2/picked-up", headers=K).status_code == 404


def _signed_init_data(user_id: int) -> str:
    data = {"auth_date": str(int(time.time())), "user": json.dumps({"id": user_id, "first_name": "X"}), "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", b"123:TEST", hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


def test_telegram_staff_login_and_notifications(client):
    me = client.get("/api/auth/me", headers=ADMIN).json()
    # Adminga Telegram ID bog'laymiz
    r = client.patch(f"/api/admin/staff/{me['id']}", headers=ADMIN, json={"telegram_id": 6862946049})
    assert r.status_code == 200 and r.json()["telegram_id"] == 6862946049

    # Shu ID boshqa xodimga berilmaydi
    r = client.post("/api/admin/staff", headers=ADMIN, json={
        "username": "sardor", "full_name": "Sardor", "role": "courier", "password": "kuryer123", "telegram_id": 6862946049})
    assert r.status_code == 409
    r = client.post("/api/admin/staff", headers=ADMIN, json={
        "username": "sardor", "full_name": "Sardor", "role": "courier", "password": "kuryer123", "telegram_id": 777})
    assert r.status_code == 201

    # Mini App ichidan parolsiz kirish
    r = client.post("/api/auth/telegram", headers={"X-Telegram-Init-Data": _signed_init_data(6862946049)})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
    tok = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/admin/stats", headers=tok).status_code == 200
    # Bog'lanmagan ID va soxta imzo
    assert client.post("/api/auth/telegram", headers={"X-Telegram-Init-Data": _signed_init_data(1)}).status_code == 404
    assert client.post("/api/auth/telegram", headers={"X-Telegram-Init-Data": "user=1&hash=00"}).status_code == 401

    # Yangi buyurtma: admin xabar oladi; kuryer faqat kuryer buyurtmasida
    SENT.clear()
    make_order(client)
    assert [c for c, _ in SENT] == [6862946049] and "Yangi buyurtma LS-00001" in SENT[0][1]
    SENT.clear()
    make_order(client, **COURIER_ORDER)
    assert sorted(c for c, _ in SENT) == [777, 6862946049]

    # /admin buyrug'i: xodimga panel tugmasi, begonaga rad
    SENT.clear()
    upd = {"update_id": 1, "message": {"chat": {"id": 6862946049, "type": "private"}, "from": {"id": 6862946049}, "text": "/admin"}}
    client.post("/api/telegram/webhook/hook", json=upd)
    assert "Admin" in SENT[-1][1]
    upd["message"]["chat"]["id"] = upd["message"]["from"]["id"] = 99
    client.post("/api/telegram/webhook/hook", json=upd)
    assert "faqat xodimlar" in SENT[-1][1]

    # Bog'lanishni olib tashlash
    r = client.patch(f"/api/admin/staff/{me['id']}", headers=ADMIN, json={"telegram_id": None})
    assert r.json()["telegram_id"] is None
    assert client.post("/api/auth/telegram", headers={"X-Telegram-Init-Data": _signed_init_data(6862946049)}).status_code == 404


def test_admin_telegram_id_linked_on_startup(monkeypatch):
    from app.auth import link_admin_telegram
    from app.config import get_settings
    from app.database import SessionLocal
    from app.models import StaffUser

    monkeypatch.setattr(get_settings(), "admin_telegram_id", 6862946049)
    with SessionLocal() as db:
        link_admin_telegram(db)
        admin = db.query(StaffUser).filter_by(username=get_settings().admin_username).one()
        assert admin.telegram_id == 6862946049
        admin.telegram_id = None
        db.commit()


# ---------------- Ro'yxatdan o'tish cheklovi: 1 Telegram ID = ko'pi bilan 2 raqam ----------------
def _tg_order(client, tg_id, phone):
    return make_order(client, phone=phone) if tg_id is None else client.post(
        "/api/orders",
        headers={"X-Telegram-Init-Data": _signed_init_data(tg_id)},
        json={
            "customer_name": "Ali",
            "phone": phone,
            "items": [{"garment_id": ids(client)[1]["Sochiq"], "service_id": ids(client)[0]["wash"], "quantity": 1}],
        },
    )


def test_miniapp_third_phone_blocked(client):
    assert _tg_order(client, 5001, "+998901111111").status_code == 201
    assert _tg_order(client, 5001, "+998902222222").status_code == 201
    # Avvalgi raqam bilan qayta buyurtma — yangi so'rov emas
    assert _tg_order(client, 5001, "90 111 11 11").status_code == 201

    r = _tg_order(client, 5001, "+998903333333")
    assert r.status_code == 403
    msg = r.json()["detail"]
    assert "ko'pi bilan 2 ta" in msg and "+998 90 111 11 11" in msg and "+998 90 222 22 22" in msg
    # Bloklangan so'rovdan keyin buyurtma ham, mijoz ham yaratilmagan
    page = client.get("/api/admin/orders", headers=ADMIN).json()
    assert page["total"] == 3
    assert all(o["customer"]["phone"] != "+998903333333" for o in page["items"])

    # Boshqa Telegram akkaunt uchun hisob alohida
    assert _tg_order(client, 5002, "+998903333333").status_code == 201
    # Telegram'siz (oddiy brauzer) buyurtmaga cheklov tegmaydi
    assert _tg_order(client, None, "+998904444444").status_code == 201


def test_bot_contact_third_phone_blocked(client):
    for phone in ("998901111111", "998902222222"):
        client.post("/api/telegram/webhook/hook", json=_contact_update(6001, 6001, phone))
        assert "ulandi" in SENT[-1][1]
    client.post("/api/telegram/webhook/hook", json=_contact_update(6001, 6001, "998903333333"))
    assert SENT[-1][0] == 6001 and SENT[-1][1].startswith("⛔") and "ko'pi bilan 2 ta" in SENT[-1][1]
    # Mini App ham shu hisobni ko'radi
    assert _tg_order(client, 6001, "+998903333333").status_code == 403
    assert _tg_order(client, 6001, "+998902222222").status_code == 201


def test_staff_exempt_from_phone_limit(client):
    me = client.get("/api/auth/me", headers=ADMIN).json()
    client.patch(f"/api/admin/staff/{me['id']}", headers=ADMIN, json={"telegram_id": 7001})
    for i in range(1, 5):
        assert _tg_order(client, 7001, f"+99890000000{i}").status_code == 201


def test_phone_limit_configurable_and_backfill(client, monkeypatch):
    from app import registration
    from app.config import get_settings
    from app.database import SessionLocal
    from app.models import TelegramPhone

    # Cheklovdan oldin bog'langan mijoz: ishga tushganda ro'yxatga yoziladi
    with SessionLocal() as db:
        from app.models import Customer
        db.add(Customer(phone="+998905555555", name="Eski", telegram_chat_id=8001))
        db.commit()
        assert registration.backfill(db) == 1
        assert registration.backfill(db) == 0
        assert db.query(TelegramPhone).filter_by(telegram_id=8001).count() == 1

    monkeypatch.setattr(get_settings(), "max_phones_per_telegram", 1)
    assert _tg_order(client, 8001, "+998906666666").status_code == 403
    assert _tg_order(client, 8001, "+998905555555").status_code == 201
