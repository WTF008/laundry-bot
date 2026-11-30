import { useCallback, useEffect, useMemo, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import {
  ApiError,
  adminApi,
  type AdminApi,
  type Garment,
  type OrderAdmin,
  type OrderPage,
  type OrderStatus,
  type Service,
  type StaffRole,
  type StaffUser,
  type Stats,
} from '../api'
import { LocationView } from '../components/LocationPicker'
import Icon, { type IconName } from '../components/Icon'
import Receipt from '../components/Receipt'
import StatusTimeline from '../components/StatusTimeline'
import { ACTION_LABEL, ROLE_LABEL, STATUS_LABEL, dateTime, money } from '../format'

export default function Admin({ token, meId, onAuthError }: { token: string; meId: number; onAuthError: () => void }) {
  const api = useMemo(() => adminApi(token), [token])
  return (
    <>
      <nav className="subtabs">
        <NavLink to="/admin" end>Buyurtmalar</NavLink>
        <NavLink to="/admin/prices">Narxlar</NavLink>
        <NavLink to="/admin/staff">Xodimlar</NavLink>
      </nav>
      <Routes>
        <Route index element={<Orders api={api} onAuthError={onAuthError} />} />
        <Route path="prices" element={<Prices api={api} onAuthError={onAuthError} />} />
        <Route path="staff" element={<StaffManage api={api} meId={meId} onAuthError={onAuthError} />} />
      </Routes>
    </>
  )
}

function useGuard(onAuthError: () => void) {
  return useCallback(
    (e: unknown, setError: (s: string) => void) => {
      if (e instanceof ApiError && e.status === 401) onAuthError()
      else setError((e as Error).message)
    },
    [onAuthError],
  )
}

// ======================= Buyurtmalar =======================
const FILTERS: { key: string; label: string }[] = [
  { key: 'active', label: 'Faol' },
  { key: 'accepted', label: STATUS_LABEL.accepted },
  { key: 'in_progress', label: STATUS_LABEL.in_progress },
  { key: 'ready', label: STATUS_LABEL.ready },
  { key: 'completed', label: STATUS_LABEL.completed },
  { key: 'cancelled', label: STATUS_LABEL.cancelled },
  { key: 'all', label: 'Hammasi' },
]

function Orders({ api, onAuthError }: { api: AdminApi; onAuthError: () => void }) {
  const guard = useGuard(onAuthError)
  const [stats, setStats] = useState<Stats | null>(null)
  const [filter, setFilter] = useState('active')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState<OrderPage | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<number | null>(null)

  const reload = useCallback(() => {
    const status = ['active', 'all'].includes(filter) ? undefined : filter
    api.orders({ status, active_only: filter === 'active', q: q.trim() || undefined, page })
      .then((d) => { setData(d); setError('') })
      .catch((e) => guard(e, setError))
    api.stats().then(setStats).catch((e) => guard(e, setError))
  }, [api, filter, q, page, guard])

  useEffect(() => {
    const t = setTimeout(reload, q ? 300 : 0)
    return () => clearTimeout(t)
  }, [reload, q])

  // Yangi buyurtmalar uchun har 30 soniyada yangilash
  useEffect(() => {
    const t = setInterval(reload, 30_000)
    return () => clearInterval(t)
  }, [reload])

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  return (
    <>
      {stats && (
        <div className="stats">
          <Stat icon="inbox" color="blue" label="Faol buyurtmalar" value={stats.active_orders} />
          <Stat icon="alert" color={stats.overdue_orders ? 'red' : 'gray'} label="Muddati o'tgan" value={stats.overdue_orders} tone={stats.overdue_orders ? 'bad' : undefined} />
          <Stat icon="checkCircle" color="green" label="Tayyor, olib ketilmagan" value={stats.by_status.ready} />
          <Stat icon="calendar" color="violet" label="Bugungi buyurtmalar" value={stats.today_orders} />
          <Stat icon="wallet" color="teal" label="Bugungi tushum" value={money(stats.today_revenue)} />
          <Stat icon="cash" color="amber" label="Tayyor, to'lanmagan" value={money(stats.unpaid_ready_total)} />
        </div>
      )}

      <div className="admin-grid">
        <section className="card list-card">
          <div className="list-tools">
            <input className="search" placeholder="Kod, ism yoki telefon…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
            <div className="chips">
              {FILTERS.map((f) => (
                <button key={f.key} className={filter === f.key ? 'chip active' : 'chip'} onClick={() => { setFilter(f.key); setPage(1) }}>
                  {f.label}
                  {stats && f.key in stats.by_status && <span>{stats.by_status[f.key as OrderStatus]}</span>}
                </button>
              ))}
            </div>
          </div>
          {error && <div className="alert error">{error}</div>}
          {data && !data.items.length && <p className="muted empty">Buyurtmalar topilmadi.</p>}
          <ul className="order-list">
            {data?.items.map((o) => (
              <li key={o.id}>
                <button className={selected === o.id ? 'active' : ''} onClick={() => setSelected(o.id)}>
                  <div className="ol-top">
                    <strong>{o.code}</strong>
                    <span className={`pill s-${o.status}`}>{STATUS_LABEL[o.status]}</span>
                  </div>
                  <div className="ol-mid">
                    {o.customer.name} · {o.customer.phone}
                  </div>
                  <div className="ol-bot">
                    <span>{o.total_pieces} dona · {money(o.total)}</span>
                    <span className="tags">
                      {o.is_express && <em className="tag">Ekspress</em>}
                      {o.delivery_type === 'courier' && <em className="tag">Kuryer</em>}
                      {o.is_overdue && <em className="tag bad">Kechikkan</em>}
                      {!o.is_paid && o.status !== 'cancelled' && <em className="tag warn">To'lanmagan</em>}
                    </span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <div className="pager">
              <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>←</button>
              <span>{page} / {pages}</span>
              <button className="btn sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>→</button>
            </div>
          )}
        </section>

        <section className="detail-col">
          {selected ? (
            <OrderDetail key={selected} id={selected} api={api} guard={guard} onChanged={reload} onClose={() => setSelected(null)} />
          ) : (
            <div className="card muted empty">Buyurtmani tanlang</div>
          )}
        </section>
      </div>
    </>
  )
}

function Stat({
  label, value, tone, icon, color,
}: {
  label: string
  value: string | number
  tone?: 'bad'
  icon: IconName
  color: 'blue' | 'red' | 'gray' | 'green' | 'violet' | 'teal' | 'amber'
}) {
  return (
    <div className={`stat ${tone ?? ''}`}>
      <span className={`stat-i c-${color}`}><Icon name={icon} size={18} /></span>
      <div>
        <div className="stat-v">{value}</div>
        <div className="stat-l">{label}</div>
      </div>
    </div>
  )
}

const NOTIF_STATE: Record<string, string> = {
  sent: 'Yuborildi',
  failed: 'Xato',
  skipped: "O'tkazib yuborildi",
  pending: 'Navbatda',
}
const NOTIF_KIND: Record<string, string> = {
  created: 'Qabul qilindi',
  ready: 'Tayyor',
  delivering: "Kuryer yo'lda",
  completed: 'Topshirildi',
  cancelled: 'Bekor qilindi',
}

function OrderDetail({
  id, api, guard, onChanged, onClose,
}: {
  id: number
  api: AdminApi
  guard: (e: unknown, set: (s: string) => void) => void
  onChanged: () => void
  onClose: () => void
}) {
  const [order, setOrder] = useState<OrderAdmin | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.order(id).then(setOrder).catch((e) => guard(e, setError))
  }, [api, id, guard])

  async function run(action: () => Promise<OrderAdmin>, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return
    setBusy(true)
    setError('')
    try {
      setOrder(await action())
      onChanged()
    } catch (e) {
      guard(e, setError)
    } finally {
      setBusy(false)
    }
  }

  if (!order) return <div className="card">{error ? <div className="alert error">{error}</div> : <div className="skeleton" />}</div>

  const forward = order.allowed_transitions.filter((s) => s !== 'cancelled')
  const canCancel = order.allowed_transitions.includes('cancelled')
  const activeStatus = ['accepted', 'in_progress', 'ready'].includes(order.status)
  const needsPayToComplete = forward.includes('completed') && !order.is_paid

  return (
    <div className="card detail">
      <div className="order-head">
        <div>
          <div className="code small">{order.code}</div>
          <div className="muted">{dateTime(order.created_at)}</div>
        </div>
        <button className="btn ghost sm" onClick={onClose} aria-label="Yopish">✕</button>
      </div>

      <div className="cust">
        <div><strong>{order.customer.name}</strong></div>
        <a href={`tel:${order.customer.phone}`}>{order.customer.phone}</a>
        <div className="muted">
          {order.telegram_linked ? 'Telegram ulangan' : 'Telegram ulanmagan — xabar yuborilmaydi'}
        </div>
        {order.delivery_type === 'courier' && <div>🚚 {order.address}</div>}
        {order.delivery_type === 'courier' && (
          <div className="muted small">
            {order.picked_up_at ? `Olib kelindi: ${dateTime(order.picked_up_at)}` : 'Kuryer hali olib kelmagan'}
            {order.out_for_delivery_at && ` · Yo'lga chiqdi: ${dateTime(order.out_for_delivery_at)}`}
            {order.courier_name && ` · Kuryer: ${order.courier_name}`}
          </div>
        )}
        {order.latitude != null && order.longitude != null && (
          <LocationView point={{ lat: order.latitude, lng: order.longitude }} />
        )}
        {order.note && <div className="note">💬 {order.note}</div>}
      </div>

      <StatusTimeline status={order.status} history={order.history} />
      {activeStatus && order.status !== 'ready' && (
        <div className={`eta ${order.is_overdue ? 'bad' : ''}`}>
          <span>{order.is_overdue ? "Muddati o'tgan!" : "Va'da qilingan vaqt"}</span>
          <strong>{dateTime(order.promised_at)}</strong>
        </div>
      )}

      {error && <div className="alert error">{error}</div>}

      {(forward.length > 0 || canCancel) && (
        <div className="actions">
          {needsPayToComplete && <p className="hint">Topshirishdan oldin to'lovni qabul qiling.</p>}
          {forward.map((s) => (
            <button
              key={s}
              className="btn primary block"
              disabled={busy || (s === 'completed' && !order.is_paid)}
              onClick={() => run(() => api.setStatus(order.id, s))}
            >
              {ACTION_LABEL[s]}
            </button>
          ))}
        </div>
      )}

      <div className="pay-box">
        {order.is_paid ? (
          <>
            <span>✓ To'langan ({order.payment_method === 'card' ? 'karta' : 'naqd'}) · {order.paid_at && dateTime(order.paid_at)}</span>
            {activeStatus && (
              <button className="btn ghost sm" disabled={busy} onClick={() => run(() => api.refund(order.id), "To'lovni qaytarasizmi?")}>
                Qaytarish
              </button>
            )}
          </>
        ) : activeStatus ? (
          <>
            <span>To'lov: <strong>{money(order.total)}</strong></span>
            <div className="row-btns">
              <button className="btn sm" disabled={busy} onClick={() => run(() => api.pay(order.id, 'cash'))}>Naqd</button>
              <button className="btn sm" disabled={busy} onClick={() => run(() => api.pay(order.id, 'card'))}>Karta</button>
            </div>
          </>
        ) : (
          <span className="muted">To'lanmagan</span>
        )}
      </div>

      <Receipt lines={order.items} {...order} qr={{ code: order.code, phone: order.customer.phone }} />

      {order.notifications.length > 0 && (
        <div className="notifs">
          <h4>Bildirishnomalar</h4>
          <ul>
            {order.notifications.map((n, i) => (
              <li key={i} title={n.error ?? ''}>
                <span>{NOTIF_KIND[n.kind] ?? n.kind}</span>
                <span className={`ns ns-${n.state}`}>{NOTIF_STATE[n.state] ?? n.state}</span>
              </li>
            ))}
          </ul>
          {order.status === 'ready' && (
            <button className="btn ghost sm" disabled={busy} onClick={() => run(() => api.notify(order.id))}>
              «Tayyor» xabarini qayta yuborish
            </button>
          )}
        </div>
      )}

      <div className="notifs">
        <h4>Tarix</h4>
        <ul className="log">
          {order.history.map((h, i) => (
            <li key={i}>
              <div>
                <span>{h.from_status === h.to_status ? h.comment : STATUS_LABEL[h.to_status]}</span>
                <span className="muted"> · {h.changed_by_name ?? 'Mijoz'}</span>
              </div>
              <span className="muted">{dateTime(h.created_at)}</span>
            </li>
          ))}
        </ul>
      </div>

      {canCancel && (
        <button
          className="btn danger-link"
          disabled={busy || order.is_paid}
          title={order.is_paid ? "Avval to'lovni qaytaring" : ''}
          onClick={() => run(() => api.setStatus(order.id, 'cancelled'), `${order.code} buyurtmasini bekor qilasizmi?`)}
        >
          Buyurtmani bekor qilish
        </button>
      )}
    </div>
  )
}

// ======================= Narxlar =======================
function Prices({ api, onAuthError }: { api: AdminApi; onAuthError: () => void }) {
  const guard = useGuard(onAuthError)
  const [services, setServices] = useState<Service[]>([])
  const [garments, setGarments] = useState<Garment[]>([])
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [newName, setNewName] = useState('')
  const [newIcon, setNewIcon] = useState('👕')

  useEffect(() => {
    api.catalog().then((c) => { setServices(c.services); setGarments(c.garments) }).catch((e) => guard(e, setError))
  }, [api, guard])

  const flash = (msg: string) => { setSaved(msg); setTimeout(() => setSaved(''), 1800) }
  const replace = (g: Garment) => setGarments((list) => list.map((x) => (x.id === g.id ? g : x)))

  async function savePrice(g: Garment, s: Service, raw: string) {
    const digits = raw.replace(/\D/g, '')
    const price = digits ? parseInt(digits, 10) : null
    const current = g.prices.find((p) => p.service_id === s.id)?.price ?? null
    if (price === current) return
    if (price !== null && price < 1000) { setError("Narx kamida 1 000 so'm bo'lsin"); return }
    try {
      replace(await api.setPrice(g.id, s.id, price))
      setError('')
      flash('Saqlandi')
    } catch (e) { guard(e, setError) }
  }

  async function patchService(s: Service, data: Partial<Service>) {
    try {
      const out = await api.updateService(s.id, data)
      setServices((l) => l.map((x) => (x.id === out.id ? out : x)))
      flash('Saqlandi')
    } catch (e) { guard(e, setError) }
  }

  async function addGarment(e: React.FormEvent) {
    e.preventDefault()
    try {
      const g = await api.createGarment(newName.trim(), newIcon || '👕')
      setGarments((l) => [...l, g])
      setNewName('')
      flash("Qo'shildi — endi narxlarini kiriting")
    } catch (err) { guard(err, setError) }
  }

  return (
    <div className="card prices">
      <div className="prices-head">
        <div>
          <h2>Narxlar ro'yxati</h2>
          <p className="muted">1 dona uchun, so'mda. Bo'sh katak — bu kiyimga shu xizmat ko'rsatilmaydi. O'zgarish faqat yangi buyurtmalarga ta'sir qiladi.</p>
        </div>
        {saved && <span className="saved">{saved}</span>}
      </div>
      {error && <div className="alert error">{error}</div>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Kiyim</th>
              {services.map((s) => (
                <th key={s.id} className={s.is_active ? '' : 'off'}>
                  <div>{s.name}</div>
                  <label className="th-hours">
                    <input
                      type="number"
                      min={1}
                      max={336}
                      defaultValue={s.turnaround_hours}
                      onBlur={(e) => {
                        const h = parseInt(e.target.value, 10)
                        if (h >= 1 && h <= 336 && h !== s.turnaround_hours) patchService(s, { turnaround_hours: h })
                      }}
                    />
                    soat
                  </label>
                  <label className="th-toggle">
                    <input type="checkbox" checked={s.is_active} onChange={(e) => patchService(s, { is_active: e.target.checked })} />
                    faol
                  </label>
                </th>
              ))}
              <th>Faol</th>
            </tr>
          </thead>
          <tbody>
            {garments.map((g) => (
              <tr key={g.id} className={g.is_active ? '' : 'off'}>
                <td className="g-cell"><span>{g.icon}</span> {g.name}</td>
                {services.map((s) => {
                  const p = g.prices.find((x) => x.service_id === s.id)?.price
                  return (
                    <td key={s.id}>
                      <input
                        key={`${g.id}-${s.id}-${p ?? ''}`}
                        className="price-input"
                        inputMode="numeric"
                        placeholder="—"
                        defaultValue={p ? p.toLocaleString('ru-RU') : ''}
                        onBlur={(e) => savePrice(g, s, e.target.value)}
                        onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
                      />
                    </td>
                  )
                })}
                <td>
                  <input
                    type="checkbox"
                    checked={g.is_active}
                    onChange={async (e) => {
                      try { replace(await api.updateGarment(g.id, { is_active: e.target.checked })) } catch (err) { guard(err, setError) }
                    }}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="add-garment" onSubmit={addGarment}>
        <input className="icon-input" value={newIcon} onChange={(e) => setNewIcon(e.target.value)} maxLength={4} aria-label="Ikonka" />
        <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Yangi kiyim turi, masalan: Galstuk" maxLength={80} />
        <button className="btn primary" disabled={newName.trim().length < 2}>Qo'shish</button>
      </form>
    </div>
  )
}

// ======================= Xodimlar =======================
function StaffManage({ api, meId, onAuthError }: { api: AdminApi; meId: number; onAuthError: () => void }) {
  const guard = useGuard(onAuthError)
  const [list, setList] = useState<StaffUser[]>([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [form, setForm] = useState({ full_name: '', username: '', password: '', role: 'washer' as StaffRole, telegram_id: '' })
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api.staff().then(setList).catch((e) => guard(e, setError))
  }, [api, guard])
  useEffect(load, [load])

  const flash = (m: string) => { setInfo(m); setError(''); setTimeout(() => setInfo(''), 2500) }

  async function create(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      const u = await api.createStaff({
        full_name: form.full_name.trim(),
        username: form.username.trim().toLowerCase(),
        password: form.password,
        role: form.role,
        telegram_id: form.telegram_id ? Number(form.telegram_id) : undefined,
      })
      setList((l) => [...l, u])
      setForm({ full_name: '', username: '', password: '', role: 'washer', telegram_id: '' })
      flash(`${u.full_name} qo'shildi. Login: ${u.username}`)
    } catch (err) {
      guard(err, setError)
    } finally {
      setBusy(false)
    }
  }

  async function patch(u: StaffUser, data: Parameters<AdminApi['updateStaff']>[1], msg: string) {
    try {
      const out = await api.updateStaff(u.id, data)
      setList((l) => l.map((x) => (x.id === out.id ? out : x)))
      flash(msg)
    } catch (err) {
      guard(err, setError)
    }
  }

  function resetPassword(u: StaffUser) {
    const p = window.prompt(`${u.full_name} uchun yangi parol (kamida 6 belgi):`)
    if (p === null) return
    if (p.length < 6) { setError("Parol kamida 6 belgidan iborat bo'lsin"); return }
    patch(u, { password: p }, 'Parol yangilandi — xodim yangi parol bilan qayta kiradi')
  }

  function setTelegram(u: StaffUser) {
    const v = window.prompt(
      `${u.full_name} uchun Telegram ID (raqam). Bo'sh qoldirsangiz — bog'lanish olib tashlanadi.\nID'ni @userinfobot orqali bilish mumkin.`,
      u.telegram_id ? String(u.telegram_id) : '',
    )
    if (v === null) return
    const id = v.replace(/\D/g, '')
    patch(u, { telegram_id: id ? Number(id) : null }, id ? `Telegram ulandi: ${id}` : "Telegram bog'lanishi olib tashlandi")
  }

  const valid = form.full_name.trim().length >= 2 && /^[a-z0-9_.]{3,40}$/.test(form.username.trim().toLowerCase()) && form.password.length >= 6

  return (
    <div className="staff-grid">
      <section className="card">
        <h2>Xodimlar</h2>
        <p className="muted small-p">Kir yuvuvchi faqat yuvish navbatini ko'radi: buyurtmani boshlaydi va «Tayyor» deb belgilaydi. Narx, to'lov va mijoz telefoni unga ko'rinmaydi.</p>
        {error && <div className="alert error">{error}</div>}
        {info && <div className="alert ok">{info}</div>}
        <ul className="staff-list">
          {list.map((u) => (
            <li key={u.id} className={u.is_active ? '' : 'off'}>
              <div className="avatar" aria-hidden>{u.full_name.slice(0, 1).toUpperCase()}</div>
              <div className="s-info">
                <strong>{u.full_name}</strong>
                <span className="muted">@{u.username} · <span className={`role r-${u.role}`}>{ROLE_LABEL[u.role]}</span>{!u.is_active && ' · o\u2018chirilgan'}</span>
                {u.telegram_id && <span className="tg-link">Telegram: {u.telegram_id}</span>}
              </div>
              <div className="s-actions">
                <button className="btn sm ghost" onClick={() => setTelegram(u)}>Telegram</button>
                <button className="btn sm ghost" onClick={() => resetPassword(u)}>Parol</button>
                {u.id === meId ? <span className="muted me-tag">Siz</span> : <button
                  className="btn sm ghost"
                  onClick={() => patch(u, { is_active: !u.is_active }, u.is_active ? "Xodim o'chirildi" : 'Xodim qayta faollashtirildi')}
                >
                  {u.is_active ? "O'chirish" : 'Faollashtirish'}
                </button>}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <form className="card" onSubmit={create}>
        <h3>Yangi xodim</h3>
        <label className="field">
          <span>Ism familiya</span>
          <input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} maxLength={100} />
        </label>
        <label className="field">
          <span>Login</span>
          <input
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value.toLowerCase().replace(/[^a-z0-9_.]/g, '') })}
            placeholder="masalan: karim"
            autoComplete="off"
            maxLength={40}
          />
        </label>
        <label className="field">
          <span>Parol <em>(kamida 6 belgi)</em></span>
          <input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" maxLength={128} />
        </label>
        <label className="field">
          <span>Telegram ID <em>(ixtiyoriy — botdan parolsiz kirish va xabarlar uchun)</em></span>
          <input
            value={form.telegram_id}
            inputMode="numeric"
            onChange={(e) => setForm({ ...form, telegram_id: e.target.value.replace(/\D/g, '').slice(0, 15) })}
            placeholder="masalan: 6862946049"
          />
        </label>
        <div className="field">
          <span>Rol</span>
          <div className="segmented">
            <button type="button" className={form.role === 'washer' ? 'active' : ''} onClick={() => setForm({ ...form, role: 'washer' })}>Kir yuvuvchi</button>
            <button type="button" className={form.role === 'courier' ? 'active' : ''} onClick={() => setForm({ ...form, role: 'courier' })}>Kuryer</button>
            <button type="button" className={form.role === 'admin' ? 'active' : ''} onClick={() => setForm({ ...form, role: 'admin' })}>Admin</button>
          </div>
        </div>
        <button className="btn primary block" disabled={!valid || busy}>Qo'shish</button>
      </form>
    </div>
  )
}
