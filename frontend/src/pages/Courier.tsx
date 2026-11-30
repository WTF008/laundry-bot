import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, courierApi, type CourierBoard, type CourierOrder, type PaymentMethod } from '../api'
import CourierMap from '../components/CourierMap'
import {
  STAGE_COLOR,
  STAGE_LABEL,
  buildRoute,
  distanceKm,
  kmLabel,
  type MapPoint,
  type Route,
  type Stage,
} from '../components/courierRoute'
import Icon, { type IconName } from '../components/Icon'
import { LocationView, type LatLng } from '../components/LocationPicker'
import { dateTime, money } from '../format'

type Tab = 'map' | Stage

const LIST_TABS: { key: Stage; title: string; empty: string; icon: IconName }[] = [
  { key: 'pickups', icon: 'box', title: 'Olib kelish', empty: "Mijozdan olib kelinadigan buyurtma yo'q" },
  { key: 'deliveries', icon: 'truck', title: 'Yetkazish', empty: "Yetkazishni kutayotgan tayyor buyurtma yo'q" },
  { key: 'on_the_way', icon: 'route', title: "Yo'lda", empty: "Hozir yo'lda buyurtma yo'q" },
  { key: 'done_today', icon: 'checkCircle', title: 'Bugun', empty: 'Bugun hali hech narsa topshirilmadi' },
]

const pointOf = (o: CourierOrder): LatLng | null =>
  o.latitude != null && o.longitude != null ? { lat: o.latitude, lng: o.longitude } : null

/** Kuryerning joriy joylashuvi (telefon GPS'i), harakatlanganda yangilanib turadi. */
function useMyLocation() {
  const [pos, setPos] = useState<LatLng | null>(null)
  const supported = 'geolocation' in navigator
  const [error, setError] = useState(supported ? '' : 'Qurilma joylashuvni aniqlay olmaydi')
  useEffect(() => {
    if (!supported) return
    const id = navigator.geolocation.watchPosition(
      (p) => {
        setPos({ lat: p.coords.latitude, lng: p.coords.longitude })
        setError('')
      },
      (e) =>
        setError(
          e.code === e.PERMISSION_DENIED
            ? 'Joylashuvga ruxsat berilmagan — masofa va marshrut ishlamaydi. Brauzer sozlamalaridan ruxsat bering.'
            : 'Joylashuv aniqlanmadi (GPS signalini tekshiring)',
        ),
      { enableHighAccuracy: true, maximumAge: 15_000, timeout: 30_000 },
    )
    return () => navigator.geolocation.clearWatch(id)
  }, [supported])
  return { pos, error }
}

/** Kuryer paneli: xarita va marshrut, olib kelish → yo'lga chiqish → topshirish va to'lov, kunlik hisob. */
export default function Courier({ token, meId, onAuthError }: { token: string; meId: number; onAuthError: () => void }) {
  const api = useMemo(() => courierApi(token), [token])
  const [board, setBoard] = useState<CourierBoard | null>(null)
  const [tab, setTab] = useState<Tab>('map')
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [route, setRoute] = useState<Route | null>(null)
  const [routing, setRouting] = useState(false)
  const { pos: myLocation, error: gpsError } = useMyLocation()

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
    const t = setInterval(load, 20_000)
    return () => clearInterval(t)
  }, [load])

  async function run(o: CourierOrder, action: () => Promise<unknown>, question?: string) {
    if (question && !window.confirm(question)) return
    setBusyId(o.id)
    try {
      await action()
      setError('')
      setRoute(null) // Ro'yxat o'zgardi — marshrutni qayta tuzish kerak
    } catch (e) {
      fail(e)
    } finally {
      setBusyId(null)
      load()
    }
  }

  // Xaritadagi faol nuqtalar: olib kelish, yetkazish va menga tegishli yo'ldagilar
  const mapPoints = useMemo<MapPoint[]>(() => {
    if (!board) return []
    const out: MapPoint[] = []
    const add = (stage: Stage, list: CourierOrder[]) =>
      list.forEach((order) => {
        const point = pointOf(order)
        if (point) out.push({ order, stage, point })
      })
    add('pickups', board.pickups)
    add('deliveries', board.deliveries)
    add('on_the_way', board.on_the_way.filter((o) => o.courier_id === meId))
    return out
  }, [board, meId])

  const noLocation = useMemo(() => {
    if (!board) return 0
    return [...board.pickups, ...board.deliveries, ...board.on_the_way].filter((o) => !pointOf(o)).length
  }, [board])

  async function makeRoute() {
    if (!myLocation || !mapPoints.length) return
    setRouting(true)
    try {
      setRoute(await buildRoute(myLocation, mapPoints))
      setError('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setRouting(false)
    }
  }

  if (!board) return error ? <div className="alert error">{error}</div> : <div className="skeleton" />

  const dist = (o: CourierOrder) => {
    const p = pointOf(o)
    return myLocation && p ? distanceKm(myLocation, p) : null
  }
  const byDistance = (list: CourierOrder[]) =>
    myLocation ? [...list].sort((a, b) => (dist(a) ?? 1e9) - (dist(b) ?? 1e9)) : list

  const actions = (o: CourierOrder, stage: Stage) => {
    const busy = busyId === o.id
    if (stage === 'pickups')
      return (
        <button
          className="btn primary block"
          disabled={busy}
          onClick={() => run(o, () => api.pickedUp(o.id), `${o.code}: ${o.total_pieces} dona kiyimni mijozdan oldingizmi?`)}
        >
          <Icon name="box" size={18} /> Olib keldim
        </button>
      )
    if (stage === 'deliveries')
      return (
        <button
          className="btn primary block"
          disabled={busy}
          onClick={() => run(o, () => api.start(o.id), `${o.code}ni olib, yo'lga chiqyapsizmi? Mijozga xabar boradi.`)}
        >
          <Icon name="truck" size={18} /> Yo'lga chiqdim
        </button>
      )
    if (stage === 'on_the_way')
      return o.courier_id === meId ? (
        <Deliver
          order={o}
          busy={busy}
          onDeliver={(m) => run(o, () => api.deliver(o.id, m))}
          onReturn={() => run(o, () => api.giveBack(o.id), `${o.code} yetkazilmadimi? Buyurtma «Yetkazish» ro'yxatiga qaytadi.`)}
        />
      ) : (
        <p className="muted small">Kuryer: {o.courier_name}</p>
      )
    return null
  }

  const selected = mapPoints.find((p) => p.order.id === selectedId)
  const counts: Record<Tab, number> = {
    map: mapPoints.length,
    pickups: board.pickups.length,
    deliveries: board.deliveries.length,
    on_the_way: board.on_the_way.length,
    done_today: board.done_today.length,
  }

  // Xarita ostidagi ro'yxat: marshrut bo'lsa — marshrut tartibida, bo'lmasa — yaqinidan
  const mapList = route
    ? [...mapPoints].sort((a, b) => (route.order.get(a.order.id) ?? 99) - (route.order.get(b.order.id) ?? 99))
    : myLocation
      ? [...mapPoints].sort((a, b) => distanceKm(myLocation, a.point) - distanceKm(myLocation, b.point))
      : mapPoints

  return (
    <>
      {error && <div className="alert error">{error}</div>}

      <div className="courier-tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'map'} className={tab === 'map' ? 'active' : ''} onClick={() => setTab('map')}>
          <Icon name="map" size={18} />
          <span className="ct-l">Xarita</span>
          <span className="count">{counts.map}</span>
        </button>
        {LIST_TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} className={tab === t.key ? 'active' : ''} onClick={() => setTab(t.key)}>
            <Icon name={t.icon} size={18} />
            <span className="ct-l">{t.title}</span>
            <span className="count">{counts[t.key]}</span>
          </button>
        ))}
      </div>

      {gpsError && <div className="alert info small">{gpsError}</div>}

      {tab === 'map' && (
        <div className="cmap-page">
          <div className="cmap-stage">
          <CourierMap
            points={mapPoints}
            myLocation={myLocation}
            route={route}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />

          <div className="route-bar">
            {route ? (
              <>
                <div className="rb-info">
                  <span className="rb-i"><Icon name="route" size={18} /></span>
                  <div>
                    <strong>{kmLabel(route.distanceKm)} · ~{route.minutes} daqiqa</strong>
                    <small>{mapPoints.length} ta manzil, eng qisqa tartibda</small>
                  </div>
                </div>
                <button className="btn sm" onClick={() => setRoute(null)} aria-label="Marshrutni tozalash"><Icon name="close" size={16} /></button>
              </>
            ) : (
              <button className="btn primary block" disabled={!myLocation || !mapPoints.length || routing} onClick={makeRoute}>
                {routing
                  ? 'Marshrut tuzilmoqda…'
                  : !myLocation
                    ? 'Marshrut uchun joylashuvingiz kerak'
                    : !mapPoints.length
                      ? "Xaritada manzil yo'q"
                      : <><Icon name="route" size={18} /> Eng qisqa marshrutni tuzish</>}
              </button>
            )}
          </div>
          </div>
          {noLocation > 0 && (
            <p className="hint">{noLocation} ta buyurtmada xaritadagi nuqta yo'q — ularni ro'yxat bo'limlarida ko'ring.</p>
          )}

          {selected && (
            <div className="selected-card">
              <CourierCard order={selected.order} stage={selected.stage} distance={dist(selected.order)} onClose={() => setSelectedId(null)}>
                {actions(selected.order, selected.stage)}
              </CourierCard>
            </div>
          )}

          {mapList.length > 0 && (
            <ol className="stop-list">
              {mapList.map((p) => {
                const n = route?.order.get(p.order.id)
                const d = dist(p.order)
                return (
                  <li key={p.order.id} className={p.order.id === selectedId ? 'sel' : ''}>
                    <button type="button" onClick={() => setSelectedId(p.order.id)}>
                      <span className="stop-n" style={{ background: STAGE_COLOR[p.stage] }}>{n ?? '•'}</span>
                      <span className="stop-main">
                        <strong>{p.order.code}</strong> · {p.order.customer.name}
                        <small>{STAGE_LABEL[p.stage]} · {p.order.address}</small>
                      </span>
                      {d != null && <span className="stop-d">{kmLabel(d)}</span>}
                    </button>
                  </li>
                )
              })}
            </ol>
          )}
        </div>
      )}

      {tab === 'done_today' && <DaySummary orders={board.done_today} meId={meId} />}

      {tab !== 'map' && (
        <div className="courier-list">
          {!board[tab].length && <p className="muted col-empty">{LIST_TABS.find((t) => t.key === tab)!.empty}</p>}
          {(tab === 'done_today' ? board[tab] : byDistance(board[tab])).map((o) => (
            <CourierCard
              key={o.id}
              order={o}
              stage={tab}
              compact={tab === 'done_today'}
              distance={tab === 'done_today' ? null : dist(o)}
              onShowOnMap={pointOf(o) && tab !== 'done_today' ? () => { setSelectedId(o.id); setTab('map') } : undefined}
            >
              {actions(o, tab)}
            </CourierCard>
          ))}
        </div>
      )}
    </>
  )
}

/** Bugungi hisob: nechta topshirildi, kuryer qancha naqd/karta oldi (kassaga topshirish uchun). */
function DaySummary({ orders, meId }: { orders: CourierOrder[]; meId: number }) {
  const mine = orders.filter((o) => o.courier_id === meId)
  const cash = mine.filter((o) => o.payment_method === 'cash').reduce((s, o) => s + (o.collected_amount ?? 0), 0)
  const card = mine.filter((o) => o.payment_method === 'card').reduce((s, o) => s + (o.collected_amount ?? 0), 0)
  return (
    <div className="day-summary">
      <div><span>Topshirdim</span><strong>{mine.length}</strong></div>
      <div className="cash"><span>Naqd oldim</span><strong>{money(cash)}</strong></div>
      <div><span>Karta</span><strong>{money(card)}</strong></div>
      {cash > 0 && <p className="hint">Kun oxirida {money(cash)} naqd pulni kassaga topshiring.</p>}
    </div>
  )
}

function Deliver({
  order, busy, onDeliver, onReturn,
}: {
  order: CourierOrder
  busy: boolean
  onDeliver: (m?: PaymentMethod) => void
  onReturn: () => void
}) {
  const ask = (how: string) => window.confirm(`${order.code}: mijozga topshirdingiz${how}?`)
  return (
    <div className="deliver">
      {order.is_paid ? (
        <button className="btn ok block" disabled={busy} onClick={() => ask('') && onDeliver()}>
          <Icon name="check" size={18} /> Topshirdim
        </button>
      ) : (
        <>
          <div className="collect">Olinadigan summa: <strong>{money(order.total)}</strong></div>
          <div className="two-btns">
            <button className="btn ok" disabled={busy} onClick={() => ask(` va ${money(order.total)} naqd oldingiz`) && onDeliver('cash')}>
              <Icon name="cash" size={18} /> Naqd oldim
            </button>
            <button className="btn ok" disabled={busy} onClick={() => ask(` va ${money(order.total)} karta orqali to'landi`) && onDeliver('card')}>
              <Icon name="card" size={18} /> Karta
            </button>
          </div>
        </>
      )}
      <button className="btn ghost sm block" disabled={busy} onClick={onReturn}>
        <Icon name="undo" size={15} /> Yetkazib bo'lmadi
      </button>
    </div>
  )
}

function CourierCard({
  order: o, stage, compact, distance, onShowOnMap, onClose, children,
}: {
  order: CourierOrder
  stage: Stage
  compact?: boolean
  distance?: number | null
  onShowOnMap?: () => void
  onClose?: () => void
  children?: React.ReactNode
}) {
  const [showMap, setShowMap] = useState(false)
  const point = pointOf(o)

  return (
    <article className={`wcard ccard ${compact ? 'compact' : ''}`} style={{ borderLeftColor: STAGE_COLOR[stage] }}>
      <div className="wc-top">
        <strong className="wc-code">{o.code}</strong>
        <span className="tags">
          {distance != null && <em className="tag">{kmLabel(distance)}</em>}
          {o.is_express && <em className="tag express"><Icon name="bolt" size={12} /> Ekspress</em>}
          {o.is_paid ? <em className="tag ok">To'langan</em> : <em className="tag warn">{money(o.total)}</em>}
          {onClose && (
            <button type="button" className="btn ghost sm icon-btn" aria-label="Yopish" onClick={onClose}><Icon name="close" size={16} /></button>
          )}
        </span>
      </div>

      <div className="cc-who">
        <strong>{o.customer.name}</strong>
        <a className="btn sm call" href={`tel:${o.customer.phone}`}><Icon name="phone" size={15} /> {o.customer.phone}</a>
      </div>
      {o.address && <div className="cc-addr"><Icon name="pin" size={16} /> <span>{o.address}</span></div>}

      {!compact && (
        <>
          {point && (
            <div className="row-btns cc-nav">
              {onShowOnMap ? (
                <button type="button" className="btn sm" onClick={onShowOnMap}><Icon name="map" size={15} /> Xaritada</button>
              ) : (
                !onClose && (
                  <button type="button" className="btn sm" onClick={() => setShowMap((v) => !v)}>
                    <Icon name="map" size={15} /> {showMap ? 'Yopish' : 'Xarita'}
                  </button>
                )
              )}
              <a className="btn sm" href={`geo:${point.lat},${point.lng}?q=${point.lat},${point.lng}`}>
                <Icon name="locate" size={15} /> Navigator
              </a>
              <a
                className="btn sm"
                target="_blank"
                rel="noreferrer"
                href={`https://www.openstreetmap.org/directions?route=%3B${point.lat}%2C${point.lng}#map=16/${point.lat}/${point.lng}`}
              >
                <Icon name="route" size={15} /> Yo'nalish
              </a>
            </div>
          )}
          {showMap && point && <LocationView point={point} />}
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
          {o.completed_at
            ? `Topshirildi: ${dateTime(o.completed_at)}${o.collected_amount ? ` · ${o.payment_method === 'card' ? 'karta' : 'naqd'} ${money(o.collected_amount)}` : ''}`
            : o.out_for_delivery_at
              ? `Yo'lga chiqdi: ${dateTime(o.out_for_delivery_at)}`
              : o.ready_at
                ? `Tayyor: ${dateTime(o.ready_at)}`
                : `Berilgan: ${dateTime(o.created_at)}`}
        </span>
      </div>
      {children}
    </article>
  )
}
