import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type OrderPublic } from '../api'
import Receipt from '../components/Receipt'
import StatusTimeline from '../components/StatusTimeline'
import { STATUS_LABEL, dateTime, formatPhone, phoneComplete, storage } from '../format'

export default function Track() {
  const [params, setParams] = useSearchParams()
  const [code, setCode] = useState(params.get('code') ?? '')
  const [phone, setPhone] = useState(formatPhone(params.get('phone') || storage('ls_phone') || ''))
  const [order, setOrder] = useState<OrderPublic | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const load = useCallback(async (c: string, p: string, silent = false) => {
    if (!silent) setLoading(true)
    try {
      setOrder(await api.track(c, p))
      setError('')
    } catch (e) {
      if (!silent) {
        setOrder(null)
        setError((e as Error).message)
      }
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  // Havoladan kelgan bo'lsa — darhol qidiramiz
  useEffect(() => {
    const c = params.get('code')
    const p = params.get('phone') || storage('ls_phone')
    if (c && p && phoneComplete(formatPhone(p))) load(c, formatPhone(p))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Faol buyurtma holatini har 30 soniyada yangilab turamiz
  useEffect(() => {
    if (!order || order.status === 'completed' || order.status === 'cancelled') return
    const t = setInterval(() => load(order.code, phone, true), 30_000)
    return () => clearInterval(t)
  }, [order, phone, load])

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const c = code.trim().toUpperCase()
    setParams({ code: c })
    load(c, phone)
  }

  const valid = code.trim().length >= 3 && phoneComplete(phone)

  return (
    <div className="page narrow">
      <div className="hero">
        <h1>Buyurtmani kuzatish</h1>
        <p>Buyurtma kodi va topshirishda ko'rsatilgan telefon raqamni kiriting.</p>
      </div>
      <form className="card track-form" onSubmit={submit}>
        <label className="field">
          <span>Buyurtma kodi</span>
          <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="LS-00001" maxLength={20} />
        </label>
        <label className="field">
          <span>Telefon</span>
          <input value={phone || '+998'} inputMode="tel" onChange={(e) => setPhone(formatPhone(e.target.value))} />
        </label>
        <button className="btn primary" disabled={!valid || loading}>{loading ? 'Qidirilmoqda…' : 'Topish'}</button>
      </form>

      {error && <div className="alert error">{error}</div>}

      {order && (
        <div className="card">
          <div className="order-head">
            <div>
              <div className="code small">{order.code}</div>
              <div className="muted">Topshirilgan: {dateTime(order.created_at)}</div>
            </div>
            <span className={`pill s-${order.status}`}>{STATUS_LABEL[order.status]}</span>
          </div>
          <StatusTimeline status={order.status} history={order.history} />
          {(order.status === 'accepted' || order.status === 'in_progress') && (
            <div className="eta">
              <span>Taxminiy tayyor bo'lish vaqti</span>
              <strong>{dateTime(order.promised_at)}</strong>
            </div>
          )}
          {order.status === 'ready' && (
            <div className="alert ok">
              {order.delivery_type === 'courier'
                ? 'Kiyimlaringiz tayyor — kuryer tez orada yetkazib beradi.'
                : 'Kiyimlaringiz tayyor — olib ketishingiz mumkin.'}
              {!order.is_paid && ' To’lov topshirishda qabul qilinadi.'}
            </div>
          )}
          {order.delivery_type === 'courier' && order.address && <div className="muted">🚚 {order.address}</div>}
          <Receipt lines={order.items} {...order} qr={{ code: order.code, phone }} />
          <div className="paid-line">{order.is_paid ? "✓ To'langan" : "To'lanmagan"}</div>
        </div>
      )}
    </div>
  )
}
