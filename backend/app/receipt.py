"""Chek: QR orqali ochiladigan alohida sahifa (faqat chek) va PDF fayl."""

from html import escape
from pathlib import Path
from urllib.parse import quote

from fpdf import FPDF

from .config import get_settings
from .lifecycle import LABELS
from .models import DeliveryType, Order, PaymentMethod
from .telegram import local_time, money

BRAND = "Toza Kir"
SUBTITLE = "Kir yuvish xizmati"


def _paid_text(o: Order) -> str:
    if not o.is_paid:
        return "To'lanmagan"
    how = "karta" if o.payment_method == PaymentMethod.CARD else "naqd"
    return f"To'langan ({how})"


def _rows(o: Order) -> list[tuple[str, str]]:
    """Jami summadan oldingi qo'shimcha qatorlar."""
    rows = []
    if o.express_fee or o.delivery_fee:
        rows.append(("Kiyimlar", money(o.items_total)))
    if o.express_fee:
        rows.append(("Ekspress", "+" + money(o.express_fee)))
    if o.delivery_fee:
        rows.append(("Kuryer", "+" + money(o.delivery_fee)))
    return rows


def _info(o: Order) -> list[tuple[str, str]]:
    info = [
        ("Sana", local_time(o.created_at)),
        ("Mijoz", o.customer.name),
        ("Holati", LABELS[o.status]),
        ("Tayyor bo'ladi", local_time(o.promised_at)),
        ("Topshirish", "Kuryer" if o.delivery_type == DeliveryType.COURIER else "O'zi olib ketadi"),
    ]
    if o.delivery_type == DeliveryType.COURIER and o.address:
        info.append(("Manzil", o.address))
    return info


# ---------------- HTML (QR skanerlanganda ochiladi) ----------------
def render_html(o: Order, phone: str) -> str:
    e = escape
    pdf_url = f"/api/receipt/{quote(o.code)}/pdf?phone={quote(phone)}"
    items = "".join(
        f'<li><div><b>{e(i.garment_name)}</b><small>{e(i.service_name)} · {i.quantity} × {e(money(i.unit_price))}</small></div>'
        f"<span>{e(money(i.line_total))}</span></li>"
        for i in o.items
    )
    info = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in _info(o))
    extra = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in _rows(o))
    paid_cls = "ok" if o.is_paid else "no"
    return f"""<!doctype html>
<html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Chek {e(o.code)} — {BRAND}</title>
<style>
:root{{--bg:#f3f6f8;--card:#fff;--ink:#0f2a3d;--ink2:#4a6273;--line:#e2e9ee;--accent:#0e8fd6;--ok:#138a5b;--bad:#c2413a}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1a22;--card:#17242e;--ink:#e8f0f5;--ink2:#9fb3c1;--line:#2a3a46}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif;padding:20px 16px 32px}}
.r{{max-width:420px;margin:0 auto;background:var(--card);border-radius:18px;padding:22px 20px;box-shadow:0 4px 20px rgba(0,0,0,.06)}}
.h{{text-align:center;border-bottom:1px dashed var(--line);padding-bottom:14px}}
.h h1{{margin:0;font-size:20px}} .h p{{margin:2px 0 10px;color:var(--ink2);font-size:13px}}
.code{{font-size:24px;font-weight:800;letter-spacing:.05em}}
dl{{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;margin:14px 0;font-size:14px}}
dt{{color:var(--ink2)}} dd{{margin:0;text-align:right;font-weight:600;overflow-wrap:anywhere}}
ul{{list-style:none;margin:0;padding:0;border-top:1px dashed var(--line)}}
li{{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-bottom:1px dashed var(--line)}}
li small{{display:block;color:var(--ink2);font-size:13px}} li span{{font-weight:600;white-space:nowrap}}
.t{{display:flex;justify-content:space-between;font-size:19px;font-weight:800;margin-top:6px}}
.paid{{text-align:center;margin-top:12px;font-weight:700}} .paid.ok{{color:var(--ok)}} .paid.no{{color:var(--bad)}}
.btn{{display:block;text-align:center;margin:20px auto 0;max-width:420px;background:var(--accent);color:#fff;text-decoration:none;font-weight:700;padding:14px;border-radius:14px}}
</style></head><body>
<div class="r">
  <div class="h"><h1>{BRAND}</h1><p>{SUBTITLE}</p><div class="code">{e(o.code)}</div></div>
  <dl>{info}</dl>
  <ul>{items}</ul>
  <dl>{extra}</dl>
  <div class="t"><span>Jami</span><span>{e(money(o.total))}</span></div>
  <div class="paid {paid_cls}">{e(_paid_text(o))}</div>
</div>
<a class="btn" href="{e(pdf_url)}" download="chek-{e(o.code)}.pdf">⬇ PDF yuklab olish</a>
</body></html>"""


# ---------------- PDF ----------------
# Kirill va o'zbek harflari (ʻ) uchun Unicode shrift kerak. Topilmasa — Helvetica.
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
]


def _font(pdf: FPDF) -> tuple[str, bool]:
    for regular, bold in _FONT_CANDIDATES:
        if Path(regular).is_file() and Path(bold).is_file():
            pdf.add_font("U", "", regular)
            pdf.add_font("U", "B", bold)
            return "U", True
    return "Helvetica", False


def _latin1(s: str) -> str:
    s = s.replace("ʻ", "'").replace("ʼ", "'").replace("‘", "'").replace("’", "'").replace("—", "-").replace("×", "x")
    return s.encode("latin-1", "replace").decode("latin-1")


W, M = 80, 6  # Chek kengligi (mm) — termoprinter formati


def render_pdf(o: Order) -> bytes:
    # 1-o'tish: balandlikni o'lchaymiz, 2-o'tish: aynan shu balandlikdagi chek
    probe = _draw(o, 1000)
    return bytes(_draw(o, probe.get_y() + M).output())


def _draw(o: Order, height: float) -> FPDF:
    inner = W - 2 * M
    info, rows = _info(o), _rows(o)

    pdf = FPDF(unit="mm", format=(W, height))
    pdf.set_margins(M, M, M)
    pdf.set_auto_page_break(False)
    pdf.add_page()
    family, unicode_ok = _font(pdf)
    t = (lambda s: s) if unicode_ok else _latin1

    def line(y_gap: float = 2):
        pdf.ln(y_gap)
        pdf.set_draw_color(170, 170, 170)
        pdf.set_dash_pattern(dash=1, gap=1)
        pdf.line(M, pdf.get_y(), W - M, pdf.get_y())
        pdf.set_dash_pattern()
        pdf.ln(y_gap)

    def pair(left: str, right: str, size: float = 9, bold: bool = False):
        pdf.set_font(family, "B" if bold else "", size)
        lw = pdf.get_string_width(t(left)) + 2
        y = pdf.get_y()
        pdf.set_xy(M, y)
        pdf.cell(lw, size * 0.5, t(left))
        pdf.set_xy(M + lw, y)
        pdf.multi_cell(inner - lw, size * 0.5, t(right), align="R")

    pdf.set_font(family, "B", 15)
    pdf.cell(inner, 7, BRAND, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(family, "", 8)
    pdf.cell(inner, 4, t(SUBTITLE), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font(family, "B", 13)
    pdf.cell(inner, 7, o.code, align="C", new_x="LMARGIN", new_y="NEXT")
    line()

    for k, v in info:
        pair(k, v, 8)
        pdf.ln(0.8)
    line()

    for i in o.items:
        pdf.set_font(family, "B", 9)
        pdf.multi_cell(inner, 4.5, t(i.garment_name), new_x="LMARGIN", new_y="NEXT")
        pair(f"{i.service_name} · {i.quantity} × {money(i.unit_price)}", money(i.line_total), 8)
        pdf.ln(1.5)
    line()

    for k, v in rows:
        pair(k, v, 8.5)
        pdf.ln(0.8)
    pair("Jami", money(o.total), 12, bold=True)
    pdf.ln(2)
    pdf.set_font(family, "B", 9)
    pdf.cell(inner, 5, t(_paid_text(o)), align="C", new_x="LMARGIN", new_y="NEXT")
    line()
    pdf.set_font(family, "", 7.5)
    site = get_settings().webapp_url.replace("https://", "").rstrip("/")
    pdf.multi_cell(inner, 3.5, t("Xizmatimizdan foydalanganingiz uchun rahmat!" + (f"\n{site}" if site else "")), align="C")
    return pdf
