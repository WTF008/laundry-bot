import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, washerApi, type OrderStatus, type WasherBoard, type WasherOrder } from '../api'
import { dateTime } from '../format'
import Icon, { type IconName } from '../components/Icon'

/** Kir yuvuvchi paneli: navbat → yuvilmoqda → bugun tayyor. Pul va mijoz ma'lumoti yo'q. */
export default function Washer({ token, onAuthError }: { token: string; onAuthError: () => void }) {
  const api = useMemo(() => washerApi(token), [token])
  const [board, setBoard] = useState<WasherBoard | null>(null)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) onAuthError()
      else setError((e as Error).message)
    },
    [onAuthError],
  )

  const load = useCallback(() => {
    api.board().then((b) => { setBoard(b); setError('') }).catch(fail)
  }, [api, fail])

  useEffect(() => {
    load()
    const t = setInterval(load, 20_000) // Yangi buyurtmalar o'zi chiqib turadi
    return () => clearInterval(t)
  }, [load])

  async function move(o: WasherOrder, to: OrderStatus) {
    if (to === 'ready' && !window.confirm(`${o.code}: ${o.total_pieces} dona kiyim tayyormi? Mijozga xabar yuboriladi.`)) return
    setBusyId(o.id)
    try {
      await api.setStatus(o.id, to)
      load()
    } catch (e) {
      fail(e)
      load()
    } finally {
      setBusyId(null)
    }
  }

  if (!board) return error ? <div className="alert error">{error}</div> : <div className="skeleton" />

  return (
    <>
      {error && <div className="alert error">{error}</div>}
      <div className="board">
        <Column icon="inbox" title="Navbatda" hint="Avval ekspress, keyin muddati yaqinlari" orders={board.queue} empty="Navbat bo'sh">
          {(o) => (
            <button className="btn primary block" disabled={busyId === o.id} onClick={() => move(o, 'in_progress')}>
              Yuvishni boshlash
            </button>
          )}
        </Column>
        <Column icon="washer" title="Yuvilmoqda" orders={board.in_progress} empty="Hozir yuvilayotgan buyurtma yo'q" accent>
          {(o) => (
            <button className="btn ok block" disabled={busyId === o.id} onClick={() => move(o, 'ready')}>
              <Icon name="check" size={18} /> Tayyor
            </button>
          )}
        </Column>
        <Column icon="checkCircle" title="Bugun tayyor" orders={board.ready_today} empty="Bugun hali tayyor bo'lgani yo'q" compact />
      </div>
    </>
  )
}

function Column({
  icon, title, hint, orders, empty, children, accent, compact,
}: {
  icon: IconName
  title: string
  hint?: string
  orders: WasherOrder[]
  empty: string
  children?: (o: WasherOrder) => React.ReactNode
  accent?: boolean
  compact?: boolean
}) {
  return (
    <section className={`col ${accent ? 'accent' : ''}`}>
      <header>
        <h2><span className="col-i"><Icon name={icon} size={17} /></span>{title} <span className="count">{orders.length}</span></h2>
        {hint && <p className="muted">{hint}</p>}
      </header>
      {!orders.length && <p className="muted col-empty">{empty}</p>}
      {orders.map((o) => (
        <article key={o.id} className={`wcard ${o.is_overdue ? 'late' : ''} ${compact ? 'compact' : ''}`}>
          <div className="wc-top">
            <strong className="wc-code">{o.code}</strong>
            <span className="tags">
              {o.is_express && <em className="tag express"><Icon name="bolt" size={12} /> Ekspress</em>}
              {o.is_overdue && <em className="tag bad">Kechikmoqda</em>}
            </span>
          </div>
          {!compact && (
            <>
              <ul className="wc-items">
                {o.items.map((i) => (
                  <li key={i.garment_name + i.service_name}>
                    <span className="qty">{i.quantity}×</span>
                    <span>{i.garment_name}</span>
                    <span className="svc">{i.service_name}</span>
                  </li>
                ))}
              </ul>
              {o.note && <div className="wc-note">💬 {o.note}</div>}
            </>
          )}
          <div className="wc-meta">
            <span>{o.total_pieces} dona</span>
            <span>
              {compact && o.ready_at ? `Tayyor: ${dateTime(o.ready_at)}` : `Muddat: ${dateTime(o.promised_at)}`}
            </span>
          </div>
          {children?.(o)}
        </article>
      ))}
    </section>
  )
}
