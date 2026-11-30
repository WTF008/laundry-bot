import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Catalog, type DeliveryType, type OrderPublic, type Quote } from '../api'
import LocationPicker, { type LatLng } from '../components/LocationPicker'
import Icon from '../components/Icon'
import Receipt from '../components/Receipt'
import { dateTime, formatPhone, hoursLabel, money, phoneComplete, storage, store } from '../format'
import { haptic, telegramName } from '../telegram'

type Cart = Record<string, number> // "garmentId:serviceId" -> soni
const key = (g: number, s: number) => `${g}:${s}`

export default function NewOrder() {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [loadError, setLoadError] = useState('')
  const [serviceId, setServiceId] = useState<number | null>(null)
  const [cart, setCart] = useState<Cart>({})
  const [express, setExpress] = useState(false)
  const [delivery, setDelivery] = useState<DeliveryType>('pickup')
  const [address, setAddress] = useState('')
  const [location, setLocation] = useState<LatLng | null>(null)
  // Manzil xaritadan avtomatik to'ldirilganmi (qo'lda yozilgan bo'lsa ustidan yozmaymiz)
  const [autoAddress, setAutoAddress] = useState(true)
  const [note, setNote] = useState('')
  const [name, setName] = useState(() => storage('ls_name') || telegramName())
  const [phone, setPhone] = useState(() => storage('ls_phone') || '+998')

  const [quote, setQuote] = useState<Quote | null>(null)
  const [quoteError, setQuoteError] = useState('')
  const [quoting, setQuoting] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const [created, setCreated] = useState<OrderPublic | null>(null)

  useEffect(() => {
    api
      .catalog()
      .then((c) => {
        setCatalog(c)
        setServiceId(c.services[0]?.id ?? null)
      })
      .catch((e) => setLoadError(e.message))
  }, [])

  const items = useMemo(
    () =>
      Object.entries(cart)
        .filter(([, q]) => q > 0)
        .map(([k, quantity]) => {
          const [garment_id, service_id] = k.split(':').map(Number)
          return { garment_id, service_id, quantity }
        }),
    [cart],
  )

  // Narxni doim serverdan olamiz (yagona haqiqat manbai). Tez-tez bosishda so'rovlar kamayishi uchun debounce.
  useEffect(() => {
    if (!items.length) {
      setQuote(null)
      setQuoteError('')
      return
    }
    let cancelled = false
    setQuoting(true)
    const t = setTimeout(() => {
      api
        .quote({ items, is_express: express, delivery_type: delivery })
        .then((q) => {
          if (!cancelled) {
            setQuote(q)
            setQuoteError('')
          }
        })
        .catch((e) => !cancelled && setQuoteError(e.message))
        .finally(() => !cancelled && setQuoting(false))
    }, 300)
    return () => {
      cancelled = true
      clearTimeout(t)
    }
  }, [items, express, delivery])

  const change = (g: number, s: number, delta: number) =>
    setCart((c) => {
      const next = Math.min(100, Math.max(0, (c[key(g, s)] ?? 0) + delta))
      const copy = { ...c }
      if (next) copy[key(g, s)] = next
      else delete copy[key(g, s)]
      return copy
    })

  const countFor = (sid: number) =>
    Object.entries(cart).reduce((n, [k, q]) => (k.endsWith(`:${sid}`) ? n + q : n), 0)

  const nameOk = name.trim().length >= 2
  const phoneOk = phoneComplete(phone)
  const locationOk = delivery === 'pickup' || location !== null
  const addressOk = delivery === 'pickup' || address.trim().length >= 5
  const canSubmit = Boolean(quote) && !quoting && !quoteError && nameOk && phoneOk && locationOk && addressOk && !submitting

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!canSubmit) return
    setSubmitting(true)
    setSubmitError('')
    try {
      const o = await api.createOrder({
        customer_name: name.trim(),
        phone,
        items,
        is_express: express,
        delivery_type: delivery,
        address: delivery === 'courier' ? address.trim() : undefined,
        latitude: delivery === 'courier' ? location?.lat : undefined,
        longitude: delivery === 'courier' ? location?.lng : undefined,
        note: note.trim() || undefined,
      })
      store('ls_name', name.trim())
      store('ls_phone', phone)
      haptic('success')
      setCreated(o)
      window.scrollTo({ top: 0 })
    } catch (err) {
      haptic('error')
      setSubmitError((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  function reset() {
    setCreated(null)
    setCart({})
    setExpress(false)
    setDelivery('pickup')
    setAddress('')
    setLocation(null)
    setAutoAddress(true)
    setNote('')
  }

  if (created) return <Success order={created} onNew={reset} />
  if (loadError) return <div className="page"><div className="alert error">{loadError}</div></div>
  if (!catalog) return <div className="page"><div className="skeleton" /></div>

  const service = catalog.services.find((s) => s.id === serviceId)
  const garments = catalog.garments
  const subtotalForFree = quote ? quote.items_total + quote.express_fee : 0
  const leftForFree = catalog.free_courier_from - subtotalForFree

  return (
    <form className="page order-layout" onSubmit={submit}>
      <section className="col-main">
        <div className="hero-banner">
          <div className="hb-text">
            <h1>Kiyimlaringiz — toza, dazmollangan va o'z vaqtida</h1>
            <p>Xizmatni tanlang, kiyim sonini kiriting — narx darhol hisoblanadi. Tayyor bo'lganda Telegram orqali xabar beramiz.</p>
          </div>
          <ul className="hb-feats">
            <li><Icon name="bolt" size={16} /> Ekspress — 2× tez</li>
            <li><Icon name="truck" size={16} /> Kuryer olib ketadi va keltiradi</li>
            <li><Icon name="bell" size={16} /> Tayyor bo'lsa — Telegram xabar</li>
          </ul>
          <svg className="hb-bubbles" viewBox="0 0 200 200" aria-hidden>
            <circle cx="150" cy="50" r="38" />
            <circle cx="95" cy="120" r="22" />
            <circle cx="170" cy="140" r="14" />
            <circle cx="60" cy="40" r="9" />
          </svg>
        </div>

        <h2 className="step"><span>1</span> Xizmat turi</h2>
        <div className="service-tabs" role="tablist">
          {catalog.services.map((s) => {
            const n = countFor(s.id)
            return (
              <button
                type="button"
                role="tab"
                aria-selected={s.id === serviceId}
                key={s.id}
                className={s.id === serviceId ? 'active' : ''}
                onClick={() => setServiceId(s.id)}
              >
                <span className="st-name">{s.name}</span>
                <span className="st-meta">{hoursLabel(s.turnaround_hours)}</span>
                {n > 0 && <span className="badge">{n}</span>}
              </button>
            )
          })}
        </div>

        <h2 className="step"><span>2</span> Kiyimlar — {service?.name.toLowerCase()}</h2>
        <div className="garment-grid">
          {garments.map((g) => {
            const price = g.prices.find((p) => p.service_id === serviceId)?.price
            const qty = serviceId ? cart[key(g.id, serviceId)] ?? 0 : 0
            const unavailable = price === undefined
            return (
              <div key={g.id} className={`garment ${qty ? 'picked' : ''} ${unavailable ? 'off' : ''}`}>
                <div className="g-icon" aria-hidden>{g.icon}</div>
                <div className="g-info">
                  <div className="g-name">{g.name}</div>
                  <div className="g-price">{unavailable ? "Bu xizmat yo'q" : money(price)}</div>
                </div>
                {!unavailable && serviceId && (
                  <div className="stepper">
                    {qty > 0 && (
                      <>
                        <button type="button" aria-label="Kamaytirish" onClick={() => change(g.id, serviceId, -1)}>−</button>
                        <input
                          inputMode="numeric"
                          aria-label={`${g.name} soni`}
                          value={qty}
                          onChange={(e) => {
                            const v = Math.min(100, Math.max(0, parseInt(e.target.value.replace(/\D/g, '') || '0', 10)))
                            change(g.id, serviceId, v - qty)
                          }}
                        />
                      </>
                    )}
                    <button type="button" aria-label="Qo'shish" className="plus" disabled={qty >= 100} onClick={() => change(g.id, serviceId, 1)}>+</button>
                  </div>
                )}
              </div>
            )
          })}
        </div>

        <h2 className="step"><span>3</span> Qo'shimcha</h2>
        <div className="card options">
          <label className="switch-row">
            <div>
              <div className="opt-title">Ekspress</div>
              <div className="opt-sub">Muddat 2 baravar qisqa, narx +{Math.round((catalog.express_multiplier - 1) * 100)}%</div>
            </div>
            <input type="checkbox" className="switch" checked={express} onChange={(e) => setExpress(e.target.checked)} />
          </label>
          <div className="segmented">
            <button type="button" className={delivery === 'pickup' ? 'active' : ''} onClick={() => setDelivery('pickup')}>
              O'zim olib ketaman
            </button>
            <button type="button" className={delivery === 'courier' ? 'active' : ''} onClick={() => setDelivery('courier')}>
              Kuryer · {money(catalog.courier_fee)}
            </button>
          </div>
          {delivery === 'courier' && (
            <>
              <div className="field">
                <span>Lokatsiya</span>
                <LocationPicker
                  value={location}
                  onChange={setLocation}
                  onAddress={(t) => autoAddress && setAddress(t.slice(0, 255))}
                />
              </div>
              <label className="field">
                <span>Manzil <em>(uy, podyezd, xonadon)</em></span>
                <input
                  value={address}
                  onChange={(e) => {
                    setAddress(e.target.value)
                    setAutoAddress(e.target.value.trim() === '')
                  }}
                  placeholder="Tuman, ko'cha, uy, xonadon"
                  maxLength={255}
                />
              </label>
              {quote && leftForFree > 0 && (
                <p className="hint">Yana {money(leftForFree)} lik buyurtmada kuryer bepul.</p>
              )}
            </>
          )}
          <label className="field">
            <span>Izoh <em>(ixtiyoriy)</em></span>
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Masalan: oq ko'ylakdagi dog'" maxLength={500} />
          </label>
        </div>

        <h2 className="step"><span>4</span> Aloqa</h2>
        <div className="card">
          <div className="two">
            <label className="field">
              <span>Ismingiz</span>
              <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={100} />
            </label>
            <label className="field">
              <span>Telefon</span>
              <input
                value={phone}
                inputMode="tel"
                autoComplete="tel"
                onChange={(e) => setPhone(formatPhone(e.target.value))}
                aria-invalid={phone.length > 5 && !phoneOk}
              />
            </label>
          </div>
        </div>
      </section>

      <aside className="col-side">
        <div className="card summary">
          <h3>Buyurtma</h3>
          {!items.length && <p className="muted">Hali kiyim tanlanmadi.</p>}
          {quoteError && <div className="alert error">{quoteError}</div>}
          {quote && !quoteError && (
            <div className={quoting ? 'dim' : ''}>
              <Receipt {...quote} />
              <div className="eta">
                <span>Tayyor bo'ladi</span>
                <strong>{dateTime(quote.promised_at)}</strong>
              </div>
            </div>
          )}
          {submitError && <div className="alert error">{submitError}</div>}
          <button className="btn primary block" disabled={!canSubmit}>
            {submitting ? 'Yuborilmoqda…' : quote ? `Topshirish · ${money(quote.total)}` : 'Topshirish'}
          </button>
          {items.length > 0 && !(nameOk && phoneOk && locationOk && addressOk) && (
            <p className="hint">
              {!nameOk
                ? 'Ismingizni kiriting'
                : !phoneOk
                  ? "Telefon raqamni to'liq kiriting"
                  : !locationOk
                    ? 'Xaritada lokatsiyani belgilang'
                    : 'Manzilni kiriting'}
            </p>
          )}
        </div>
      </aside>
    </form>
  )
}

function Success({ order, onNew }: { order: OrderPublic; onNew: () => void }) {
  const trackUrl = `/track?code=${order.code}&phone=${encodeURIComponent(storage('ls_phone'))}`
  return (
    <div className="page narrow">
      <div className="card success">
        <div className="success-icon" aria-hidden>✓</div>
        <h1>Buyurtma qabul qilindi</h1>
        <div className="code">{order.code}</div>
        <p className="muted">Bu kodni saqlab qo'ying — kiyimlarni olishda kerak bo'ladi.</p>
        <div className="eta big">
          <span>Tayyor bo'ladi</span>
          <strong>{dateTime(order.promised_at)}</strong>
        </div>
        <Receipt lines={order.items} {...order} qr={{ code: order.code, phone: storage('ls_phone') }} />
        {order.delivery_type === 'courier' && order.address && (
          <div className="muted center">🚚 {order.address}</div>
        )}
        {order.telegram_linked ? (
          <div className="alert ok">Tayyor bo'lganda Telegram orqali xabar beramiz.</div>
        ) : (
          <div className="alert info">
            Tayyor bo'lganda xabar olish uchun Telegram botimizga kiring va telefon raqamingizni yuboring.
          </div>
        )}
        <div className="row-btns">
          <Link to={trackUrl} className="btn">Holatini kuzatish</Link>
          <button className="btn primary" onClick={onNew}>Yangi buyurtma</button>
        </div>
      </div>
    </div>
  )
}
