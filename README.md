# Toza Kir — Laundry Service Bot

Kiyimlarni yuvishga topshirish, kiyim turi va sonini kiritish, narxni hisoblash va kiyim tayyor bo'lganda Telegram orqali xabar berish tizimi.

| Qism | Texnologiya |
|---|---|
| Backend | FastAPI, SQLAlchemy 2, Pydantic v2 (SQLite, PostgreSQL'ga o'tsa bo'ladi) |
| Frontend | React 19, TypeScript, Vite, React Router |
| Bot | Telegram Bot API (webhook yoki polling) + Mini App |

## Imkoniyatlar

**Mijoz uchun (web yoki Telegram Mini App)**
- Xizmat turini tanlash: yuvish, yuvish + dazmol, dazmollash, kimyoviy tozalash
- Kiyim turi va sonini kiritish (har bir xizmat uchun alohida)
- Ekspress (narxi +50%, muddati 2 baravar qisqa), kuryer (15 000 so'm, 200 000 so'mdan yuqori buyurtmaga bepul)
- Narx va tayyor bo'lish vaqti darhol hisoblanadi
- Buyurtmani kod + telefon raqam orqali kuzatish

## Rollar

| Rol | Kirish | Nima qila oladi |
|---|---|---|
| **Mijoz** | Login yo'q | Buyurtma beradi, kod + telefon bilan kuzatadi, Telegram'da xabar oladi |
| **Kir yuvuvchi** | Login + parol | Navbatni ko'radi (avval ekspress, keyin muddati yaqinlari); «Yuvishni boshlash» va «Tayyor» tugmalarini bosadi. «Tayyor» bosilganda mijozga xabar ketadi. **Narx, to'lov, mijoz telefoni va manzili unga ko'rinmaydi**, server ularni umuman qaytarmaydi |
| **Kuryer** | Login + parol | Kuryer buyurtmalarini ko'radi (mijoz ismi, telefoni, manzili, xaritadagi nuqta, olinadigan summa). «Olib keldim»: kiyim mijozdan olib kelindi va endi kir yuvuvchi navbatiga tushadi. «Yo'lga chiqdim»: mijozga Telegram xabari boradi. «Topshirdim»: to'lanmagan bo'lsa naqd yoki karta tanlanadi, buyurtma yopiladi. «Yetkazib bo'lmadi»: buyurtma ro'yxatga qaytadi. Boshqa kuryer olgan buyurtmani topshira olmaydi |
| **Admin** | Login + parol | Hamma narsa: buyurtmalar, to'lov va pul qaytarish, topshirish, bekor qilish, narxlar, statistika, **xodimlarni qo'shish, o'chirish va parolini tiklash** |

- Har bir status o'zgarishida **kim o'zgartirgani** tarixda yoziladi.
- Birinchi admin `.env` faylidagi `ADMIN_USERNAME` va `ADMIN_PASSWORD` bilan avtomatik yaratiladi (standart holatda `admin` / `admin12345`). **Kirgach, parolni darhol o'zgartiring.**
- Parollar PBKDF2 bilan xeshlanadi. 5 marta noto'g'ri kiritilsa, login 5 daqiqaga bloklanadi.
- Xodim o'chirilsa yoki paroli o'zgartirilsa, uning barcha sessiyalari darhol yopiladi.
- Oxirgi faol adminni o'chirib bo'lmaydi.

**Admin panel (`/admin`)**
- Statistika: faol, muddati o'tgan, bugungi tushum, tayyor bo'lib to'lanmagan buyurtmalar
- Buyurtmalarni qidirish va holat bo'yicha filtrlash
- Holatni o'zgartirish (faqat ruxsat etilgan keyingi bosqichga), to'lovni qabul qilish yoki qaytarish
- Bildirishnomalar jurnali va «Tayyor» xabarini qayta yuborish
- Narxlar jadvali: kiyim × xizmat, muddatlar, kiyim yoki xizmatni o'chirib qo'yish
- Xodimlar: kir yuvuvchi yoki admin qo'shish, o'chirish, parolni tiklash

**Telegram bot**
- `/start`: telefon raqamni ulash tugmasi va Mini App'ni ochish
- Kontakt yuborilgach buyurtmalar shu chatga bog'lanadi
- **Bitta Telegram akkaunt ko'pi bilan 2 ta raqam bilan ro'yxatdan o'ta oladi**, 3-raqam bloklanadi (pastda batafsil)
- `/orders`: faol buyurtmalar, `/status LS-00001`: bitta buyurtma holati
- Avtomatik xabarlar: qabul qilindi, **tayyor**, topshirildi, bekor qilindi

## Biznes qoidalari (mantiq)

- **Narxni faqat server hisoblaydi.** Frontend summani ko'rsatadi, xolos. Klient yuborgan narx e'tiborga olinmaydi.
- **Narx buyurtmaga qotiriladi.** Admin narxni o'zgartirsa, oldingi buyurtmalar o'zgarmaydi. Kiyim va xizmat nomlari ham chekda saqlanib qoladi.
- **Mantiqsiz juftliklar yo'q.** Masalan, paltoni oddiy yuvib bo'lmaydi, ko'rpa dazmollanmaydi. Narx kiritilmagan juftlik buyurtma qilinmaydi.
- **Holatlar qat'iy tartibda o'zgaradi:**
  ```
  accepted ──► in_progress ──► ready ──► completed
      └──────────► cancelled ◄──┘
  ```
  - Bosqichni sakrab o'tib bo'lmaydi.
  - Tayyor bo'lgan buyurtmani bekor qilib bo'lmaydi, chunki kiyim allaqachon yuvilgan.
  - To'lanmagan buyurtma topshirilmaydi.
  - To'langan buyurtmani bekor qilishdan oldin pul qaytariladi.
- **Tayyor bo'lish vaqti** eng uzoq xizmat muddatidan hisoblanadi (ekspressda yarmi), keyingi to'liq soatga yaxlitlanadi va **ish vaqtiga** (09:00–20:00) suriladi. Tungi 03:00 ga va'da berilmaydi.
- Bitta pozitsiyada 1–100 dona bo'ladi. Bir xil kiyim + xizmat qatorlari birlashtiriladi.
- Telefon raqam `+998XXXXXXXXX` ko'rinishiga keltiriladi.
- **Xavfsizlik:**
  - Buyurtmani faqat kod **va** telefon bilan ko'rish mumkin.
  - Botda faqat o'z kontaktini ulash mumkin (boshqa odamning kontaktini yuborib bo'lmaydi).
  - **Bitta Telegram ID = ko'pi bilan 2 ta raqam** (`MAX_PHONES_PER_TELEGRAM`). Raqam botda kontakt yuborilganda
    yoki Mini App ichida buyurtma berilganda ro'yxatga tushadi; ikkalasi uchun hisob umumiy. Avval ishlatilgan raqam
    bilan qayta kelish yangi so'rov hisoblanmaydi. 3-raqam bilan so'rov bloklanadi: botda ⛔ xabari, Mini App'da
    buyurtma yaratilmaydi (HTTP 403) va foydalanuvchiga qaysi raqamlari ro'yxatda ekani ko'rsatiladi.
    Faol xodimlar (Telegram ID'si bog'langan) mijozlar nomidan buyurtma bera olishi uchun cheklovdan ozod.
    Telegram'siz (oddiy brauzerdan) berilgan buyurtmaga cheklov qo'llanmaydi, chunki u yerda Telegram ID yo'q.
  - Mini App ma'lumoti (`initData`) HMAC orqali tekshiriladi.
  - Admin API Bearer token bilan himoyalangan.
- Telegram sekin ishlasa ham admin kutib qolmaydi: xabarlar fon vazifasida yuboriladi va natijasi (`sent/failed/skipped`) jurnalga yoziladi.

## Ishga tushirish

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # ADMIN_PASSWORD va TELEGRAM_BOT_TOKEN ni yozing
uvicorn app.main:app --reload --port 8000
```
Birinchi ishga tushishda baza yaratiladi va namunaviy narxlar ro'yxati yoziladi. API hujjatlari: http://localhost:8000/docs

Testlar: `pytest -q` (40 ta test).

> Oldingi versiyadan yangilayotgan bo'lsangiz: bazada yangi jadvallar va ustunlar bor. Sinov bazasi bo'lsa, `laundry.db` faylini o'chirib, qayta ishga tushiring.

### Frontend
```bash
cd frontend
npm install
npm run dev        # http://localhost:5173  (/api → localhost:8000 ga proxy)
```
Production: `npm run build`. `dist/` papkasini nginx orqali bering, `/api` ni backendga proxy qiling. Backend boshqa domenda bo'lsa, `VITE_API_URL=https://api.example.uz` bilan build qiling va backend `.env` faylidagi `CORS_ORIGINS` ga frontend manzilini qo'shing.

### Telegram bot
1. @BotFather'da bot yarating va tokenni `.env` faylidagi `TELEGRAM_BOT_TOKEN` ga yozing.
2. **Lokal sinov (polling):** `python -m app.bot_polling` (backend bilan parallel ishlaydi).
3. **Production (webhook):**
   ```bash
   curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://SIZNING-DOMEN/api/telegram/webhook/<TELEGRAM_WEBHOOK_SECRET>"
   ```
4. **Mini App:** frontend HTTPS'da turgan manzilni `WEBAPP_URL` ga yozing. BotFather'da `/setmenubutton` orqali ham ulashingiz mumkin. Mini App ichida berilgan buyurtma haqidagi xabarlar avtomatik shu foydalanuvchiga keladi.

## Tuzilma
```
backend/app/
  main.py          FastAPI ilova, CORS, boshlang'ich ma'lumot
  config.py        .env sozlamalari
  models.py        Customer, TelegramPhone, GarmentType, ServiceType, PriceItem, Order, OrderItem, StatusHistory, Notification
  pricing.py       Narx va muddat hisoblash (yagona manba)
  lifecycle.py     Holatlar va ruxsat etilgan o'tishlar
  telegram.py      Xabar matnlari, yuborish, initData tekshiruvi, bot buyruqlari
  auth.py          Parol xeshi, sessiyalar, login bloklash
  services.py      Status o'zgartirish + bildirishnoma (admin va kir yuvuvchi uchun umumiy)
  registration.py  Ro'yxatdan o'tish cheklovi: 1 Telegram ID = ko'pi bilan 2 raqam
  routers/         public, auth (login), admin, washer (kir yuvuvchi), bot (webhook)
  bot_polling.py   Lokal polling rejimi
backend/tests/     API testlari
frontend/src/
  pages/           NewOrder, Track, Staff (kirish), Admin, Washer
  components/      Receipt, StatusTimeline
  api.ts           Turlangan API klient
```

## Bepul deploy (Render + Netlify)

| Qism | Qayerda | Tarif |
|---|---|---|
| Backend (FastAPI) | Render Web Service, `backend/` papkasi | Free |
| Baza | Render Postgres | Free (30 kun amal qiladi) |
| Frontend | Netlify, `netlify.toml` orqali | Free |

**Render (backend):** Root Directory `backend`, Build `pip install -r requirements.txt`,
Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, Health check `/api/health`.
Muhit o'zgaruvchilari: `DATABASE_URL`, `CORS_ORIGINS` (Netlify manzili), `WEBAPP_URL` (Netlify manzili),
`ADMIN_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, ixtiyoriy `MAX_PHONES_PER_TELEGRAM` (standart 2).
Token bo'lsa, backend ishga tushganda Telegram webhook'ni o'zi o'rnatadi (`RENDER_EXTERNAL_URL` orqali).

**Netlify (frontend):** sozlamalar `netlify.toml` da. Backend manzili `VITE_API_URL` da.

> Bepul tarif cheklovlari: backend 15 daqiqa so'rov bo'lmasa uxlaydi va birinchi so'rovda ~1 daqiqada uyg'onadi.
> Bepul Postgres 30 kundan keyin tugaydi — undan oldin ma'lumotni zaxiralang yoki pullik tarifga o'ting.
> Render'da faqat webhook ishlaydi: lokal `app.tunnel` / `app.bot_polling` ni bir vaqtda ishga tushirmang.
