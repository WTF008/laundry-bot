import type { CourierOrder } from '../api'
import type { LatLng } from './LocationPicker'

export type Stage = 'pickups' | 'deliveries' | 'on_the_way' | 'done_today'

export const STAGE_COLOR: Record<Stage, string> = {
  pickups: '#e08a00',
  deliveries: '#0e8fd6',
  on_the_way: '#138a5b',
  done_today: '#8399a8',
}
export const STAGE_LABEL: Record<Stage, string> = {
  pickups: 'Olib kelish',
  deliveries: 'Yetkazish',
  on_the_way: "Yo'lda",
  done_today: 'Topshirilgan',
}

export interface MapPoint {
  order: CourierOrder
  stage: Stage
  point: LatLng
}

export interface Route {
  /** Buyurtma id -> marshrutdagi tartib raqami (1, 2, ...) */
  order: Map<number, number>
  distanceKm: number
  minutes: number
  line: [number, number][]
}

/** Ikki nuqta orasidagi masofa (km), to'g'ri chiziq bo'yicha. */
export function distanceKm(a: LatLng, b: LatLng): number {
  const R = 6371
  const rad = (d: number) => (d * Math.PI) / 180
  const dLat = rad(b.lat - a.lat)
  const dLng = rad(b.lng - a.lng)
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}

export function kmLabel(km: number): string {
  return km < 1 ? `${Math.round(km * 1000)} m` : `${km.toFixed(1)} km`
}

/**
 * Eng qisqa aylanma yo'l: joriy joydan boshlab barcha nuqtalarni aylanib chiqish.
 * OpenStreetMap ma'lumotlari asosidagi OSRM (ochiq marshrut xizmati) ishlatiladi.
 */
export async function buildRoute(from: LatLng, points: MapPoint[]): Promise<Route> {
  const coords = [from, ...points.map((p) => p.point)].map((p) => `${p.lng},${p.lat}`).join(';')
  const url =
    `https://router.project-osrm.org/trip/v1/driving/${coords}` +
    '?source=first&roundtrip=false&overview=full&geometries=geojson'
  const r = await fetch(url)
  const d = await r.json().catch(() => null)
  if (!r.ok || d?.code !== 'Ok') throw new Error("Marshrut tuzib bo'lmadi. Birozdan so'ng qayta urinib ko'ring.")
  const order = new Map<number, number>()
  // waypoints[i] — kiritilgan i-nuqta; waypoint_index — marshrutdagi o'rni (0 — kuryerning o'zi)
  d.waypoints.forEach((w: { waypoint_index: number }, i: number) => {
    if (i > 0) order.set(points[i - 1].order.id, w.waypoint_index)
  })
  const trip = d.trips[0]
  return {
    order,
    distanceKm: trip.distance / 1000,
    minutes: Math.round(trip.duration / 60),
    line: trip.geometry.coordinates.map(([lng, lat]: [number, number]) => [lat, lng]),
  }
}
