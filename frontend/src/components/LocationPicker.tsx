import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { currentLocation } from '../telegram'

export interface LatLng {
  lat: number
  lng: number
}

const TASHKENT: LatLng = { lat: 41.3111, lng: 69.2797 }

// Bundler bilan rasm yo'llari buzilmasligi uchun marker — oddiy HTML
const pin = L.divIcon({
  className: 'map-pin',
  html: '<span></span>',
  iconSize: [30, 42],
  iconAnchor: [15, 40],
})

function tiles(map: L.Map) {
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map)
}

function osmLink(p: LatLng): string {
  return `https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lng}#map=18/${p.lat}/${p.lng}`
}

/** Nominatim (OpenStreetMap) orqali koordinatadan manzil matni. */
async function reverseGeocode(p: LatLng): Promise<string> {
  const qs = new URLSearchParams({
    format: 'jsonv2',
    lat: String(p.lat),
    lon: String(p.lng),
    zoom: '18',
    'accept-language': 'uz,en',
  })
  const r = await fetch(`https://nominatim.openstreetmap.org/reverse?${qs}`)
  if (!r.ok) return ''
  const d = await r.json()
  const a = d.address ?? {}
  const parts = [
    a.city || a.town || a.village || a.county,
    a.city_district || a.suburb || a.neighbourhood,
    a.road,
    a.house_number,
  ].filter(Boolean)
  return parts.length ? parts.join(', ') : (d.display_name ?? '')
}

interface PickerProps {
  value: LatLng | null
  onChange: (p: LatLng) => void
  /** Nuqta o'zgarganda topilgan manzil matni */
  onAddress?: (text: string) => void
}

/** Kuryer uchun: xaritada nuqtani belgilash (bosish yoki markerni surish) yoki GPS orqali aniqlash. */
export default function LocationPicker({ value, onChange, onAddress }: PickerProps) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const marker = useRef<L.Marker | null>(null)
  const cb = useRef({ onChange, onAddress })
  useEffect(() => {
    cb.current = { onChange, onAddress }
  })
  const [locating, setLocating] = useState(false)
  const [error, setError] = useState('')

  function place(p: LatLng, fly = false) {
    const m = map.current
    if (!m) return
    if (!marker.current) {
      marker.current = L.marker(p, { icon: pin, draggable: true }).addTo(m)
      marker.current.on('dragend', () => {
        const ll = marker.current!.getLatLng()
        pick({ lat: ll.lat, lng: ll.lng })
      })
    } else {
      marker.current.setLatLng(p)
    }
    if (fly) m.setView(p, Math.max(m.getZoom(), 17))
  }

  function pick(p: LatLng) {
    setError('')
    cb.current.onChange(p)
    reverseGeocode(p)
      .then((t) => t && cb.current.onAddress?.(t))
      .catch(() => {})
  }

  useEffect(() => {
    if (!el.current) return
    const m = L.map(el.current, { zoomControl: true }).setView(value ?? TASHKENT, value ? 17 : 12)
    tiles(m)
    m.on('click', (e: L.LeafletMouseEvent) => {
      const p = { lat: e.latlng.lat, lng: e.latlng.lng }
      place(p)
      pick(p)
    })
    map.current = m
    if (value) place(value)
    return () => {
      m.remove()
      map.current = null
      marker.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function locate() {
    setLocating(true)
    setError('')
    try {
      const p = await currentLocation()
      place(p, true)
      pick(p)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLocating(false)
    }
  }

  return (
    <div className="loc-picker">
      <button type="button" className="btn block" onClick={locate} disabled={locating}>
        {locating ? 'Aniqlanmoqda…' : '📍 Joylashuvimni aniqlash'}
      </button>
      <div ref={el} className="map" />
      <p className="hint">
        {value
          ? 'Nuqta belgilandi. Kerak bo‘lsa, markerni surib aniqlashtiring.'
          : 'Xaritada uyingiz joylashgan nuqtani bosing yoki joylashuvni aniqlang.'}
      </p>
      {error && <div className="alert error">{error}</div>}
    </div>
  )
}

/** Faqat ko'rish uchun xarita (admin paneli). */
export function LocationView({ point }: { point: LatLng }) {
  const el = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!el.current) return
    const m = L.map(el.current, { scrollWheelZoom: false }).setView(point, 16)
    tiles(m)
    L.marker(point, { icon: pin }).addTo(m)
    return () => {
      m.remove()
    }
  }, [point.lat, point.lng]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="loc-view">
      <div ref={el} className="map small" />
      <a href={osmLink(point)} target="_blank" rel="noreferrer">
        OpenStreetMap'da ochish ↗
      </a>
    </div>
  )
}
