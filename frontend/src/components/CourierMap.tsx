import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import Icon from './Icon'
import type { LatLng } from './LocationPicker'
import { STAGE_COLOR, STAGE_LABEL, type MapPoint, type Route, type Stage } from './courierRoute'

function pin(color: string, label: string, selected: boolean) {
  return L.divIcon({
    className: `cpin ${selected ? 'sel' : ''}`,
    html: `<span style="--c:${color}"><b>${label}</b></span>`,
    iconSize: [34, 44],
    iconAnchor: [17, 42],
  })
}

const me = L.divIcon({ className: 'me-dot', html: '<span></span>', iconSize: [22, 22], iconAnchor: [11, 11] })

/** Barcha buyurtmalar bitta xaritada: rang — bosqich, raqam — marshrutdagi tartib. */
export default function CourierMap({
  points, myLocation, route, selectedId, onSelect,
}: {
  points: MapPoint[]
  myLocation: LatLng | null
  route: Route | null
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const layer = useRef<L.LayerGroup | null>(null)
  const fitted = useRef(false)
  const select = useRef(onSelect)
  const [followMe, setFollowMe] = useState(false)

  useEffect(() => {
    select.current = onSelect
  })

  useEffect(() => {
    if (!el.current) return
    const m = L.map(el.current).setView([41.3111, 69.2797], 12)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m)
    layer.current = L.layerGroup().addTo(m)
    map.current = m
    return () => {
      m.remove()
      map.current = null
      layer.current = null
      fitted.current = false
    }
  }, [])

  // Markerlar, joriy joy va marshrut chizig'i
  useEffect(() => {
    const m = map.current
    const g = layer.current
    if (!m || !g) return
    g.clearLayers()
    if (route) L.polyline(route.line, { color: '#0e8fd6', weight: 5, opacity: 0.75 }).addTo(g)
    for (const p of points) {
      const n = route?.order.get(p.order.id)
      const label = n ? String(n) : p.stage === 'pickups' ? '↑' : p.stage === 'done_today' ? '✓' : '↓'
      L.marker(p.point, {
        icon: pin(STAGE_COLOR[p.stage], label, p.order.id === selectedId),
        zIndexOffset: p.order.id === selectedId ? 1000 : 0,
      })
        .on('click', () => select.current(p.order.id))
        .addTo(g)
    }
    if (myLocation) L.marker(myLocation, { icon: me, zIndexOffset: 2000 }).addTo(g)

    // Birinchi marta — barcha nuqtalar ko'rinadigan qilib moslaymiz
    if (!fitted.current) {
      const all = [...points.map((p) => p.point), ...(myLocation ? [myLocation] : [])]
      if (all.length) {
        m.fitBounds(L.latLngBounds(all.map((p) => [p.lat, p.lng])), { padding: [40, 40], maxZoom: 16 })
        fitted.current = true
      }
    }
  }, [points, myLocation, route, selectedId])

  useEffect(() => {
    if (followMe && myLocation) map.current?.setView(myLocation, Math.max(map.current.getZoom(), 15))
  }, [followMe, myLocation])

  useEffect(() => {
    const p = points.find((x) => x.order.id === selectedId)
    if (p) map.current?.panTo(p.point)
  }, [selectedId]) // eslint-disable-line react-hooks/exhaustive-deps

  function fitAll() {
    const all = [...points.map((p) => p.point), ...(myLocation ? [myLocation] : [])]
    if (all.length) map.current?.fitBounds(L.latLngBounds(all.map((p) => [p.lat, p.lng])), { padding: [40, 40], maxZoom: 16 })
    setFollowMe(false)
  }

  return (
    <div className="cmap-wrap">
      <div ref={el} className="cmap" />
      <div className="cmap-tools">
        <button type="button" className="btn sm icon-btn" onClick={fitAll} aria-label="Barcha nuqtalar" title="Barcha nuqtalar"><Icon name="expand" size={18} /></button>
        <button type="button" className={`btn sm icon-btn ${followMe ? 'primary' : ''}`} onClick={() => setFollowMe((v) => !v)} disabled={!myLocation} aria-label="Meni kuzatish" title="Meni kuzatish">
          <Icon name="locate" size={18} />
        </button>
      </div>
      <div className="cmap-legend">
        {(Object.keys(STAGE_COLOR) as Stage[]).filter((s) => s !== 'done_today').map((s) => (
          <span key={s}><i style={{ background: STAGE_COLOR[s] }} />{STAGE_LABEL[s]}</span>
        ))}
        <span><i className="me" />Siz</span>
      </div>
    </div>
  )
}
