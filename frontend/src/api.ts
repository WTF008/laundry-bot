import { telegramInitData } from './telegram'

export type OrderStatus = 'accepted' | 'in_progress' | 'ready' | 'completed' | 'cancelled'
export type DeliveryType = 'pickup' | 'courier'
export type PaymentMethod = 'cash' | 'card'

export interface Service {
  id: number
  code: string
  name: string
  turnaround_hours: number
  is_active: boolean
}
export interface Garment {
  id: number
  name: string
  icon: string
  is_active: boolean
  prices: { service_id: number; price: number }[]
}
export interface Catalog {
  services: Service[]
  garments: Garment[]
  express_multiplier: number
  courier_fee: number
  free_courier_from: number
}

export interface ItemIn {
  garment_id: number
  service_id: number
  quantity: number
}
export interface QuoteIn {
  items: ItemIn[]
  is_express: boolean
  delivery_type: DeliveryType
}
export interface QuoteLine extends ItemIn {
  garment_name: string
  service_name: string
  unit_price: number
  line_total: number
}
export interface Quote {
  lines: QuoteLine[]
  total_pieces: number
  items_total: number
  express_fee: number
  delivery_fee: number
  total: number
  promised_at: string
  turnaround_hours: number
}
export interface OrderCreate extends QuoteIn {
  customer_name: string
  phone: string
  address?: string
  latitude?: number
  longitude?: number
  note?: string
}

export interface History {
  from_status: OrderStatus | null
  to_status: OrderStatus
  comment: string | null
  created_at: string
}
export interface OrderPublic {
  code: string
  status: OrderStatus
  is_express: boolean
  delivery_type: DeliveryType
  address: string | null
  latitude: number | null
  longitude: number | null
  items: { garment_name: string; service_name: string; quantity: number; unit_price: number; line_total: number }[]
  total_pieces: number
  items_total: number
  express_fee: number
  delivery_fee: number
  total: number
  is_paid: boolean
  created_at: string
  promised_at: string
  ready_at: string | null
  completed_at: string | null
  history: History[]
  telegram_linked: boolean
}
export interface CustomerOut {
  id: number
  name: string
  phone: string
  telegram_linked: boolean
}
export type StaffRole = 'admin' | 'washer' | 'courier'
export interface StaffUser {
  id: number
  username: string
  full_name: string
  role: StaffRole
  is_active: boolean
  telegram_id: number | null
  created_at: string
}
export interface HistoryAdmin extends History {
  changed_by_name: string | null
}
export interface WasherOrder {
  id: number
  code: string
  status: OrderStatus
  is_express: boolean
  note: string | null
  items: { garment_name: string; service_name: string; quantity: number }[]
  total_pieces: number
  created_at: string
  promised_at: string
  ready_at: string | null
  is_overdue: boolean
  allowed_transitions: OrderStatus[]
}
export interface WasherBoard {
  queue: WasherOrder[]
  in_progress: WasherOrder[]
  ready_today: WasherOrder[]
}

export interface CourierOrder {
  id: number
  code: string
  status: OrderStatus
  is_express: boolean
  customer: CustomerOut
  address: string | null
  latitude: number | null
  longitude: number | null
  note: string | null
  items: { garment_name: string; service_name: string; quantity: number }[]
  total_pieces: number
  total: number
  is_paid: boolean
  created_at: string
  promised_at: string
  ready_at: string | null
  completed_at: string | null
  picked_up_at: string | null
  out_for_delivery_at: string | null
  courier_id: number | null
  courier_name: string | null
  payment_method: PaymentMethod | null
  collected_amount: number | null
}
export interface CourierBoard {
  pickups: CourierOrder[]
  deliveries: CourierOrder[]
  on_the_way: CourierOrder[]
  done_today: CourierOrder[]
}

export interface OrderAdmin extends Omit<OrderPublic, 'history'> {
  picked_up_at: string | null
  out_for_delivery_at: string | null
  courier_name: string | null
  history: HistoryAdmin[]
  id: number
  customer: CustomerOut
  note: string | null
  payment_method: PaymentMethod | null
  paid_at: string | null
  notifications: { kind: string; state: string; error: string | null; created_at: string }[]
  allowed_transitions: OrderStatus[]
  is_overdue: boolean
}
export interface OrderListItem {
  id: number
  code: string
  status: OrderStatus
  customer: CustomerOut
  total_pieces: number
  total: number
  is_paid: boolean
  is_express: boolean
  delivery_type: DeliveryType
  created_at: string
  promised_at: string
  is_overdue: boolean
}
export interface OrderPage {
  items: OrderListItem[]
  total: number
  page: number
  page_size: number
}
export interface Stats {
  by_status: Record<OrderStatus, number>
  active_orders: number
  overdue_orders: number
  today_orders: number
  today_revenue: number
  unpaid_ready_total: number
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// FastAPI xatolarini o'qiladigan matnga aylantirish
function errorText(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const msg = String((detail[0] as { msg?: string }).msg ?? '')
    return msg.replace(/^Value error, /, '') || "Ma'lumotlar noto'g'ri"
  }
  if (status >= 500) return "Serverda xatolik. Birozdan so'ng qayta urinib ko'ring."
  return `Xatolik (${status})`
}

const BASE = import.meta.env.VITE_API_URL ?? ''

async function request<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  const tg = telegramInitData()
  if (tg) headers['X-Telegram-Init-Data'] = tg
  let res: Response
  try {
    res = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers as object) } })
  } catch {
    throw new ApiError(0, "Server bilan aloqa yo'q. Internetni tekshiring.")
  }
  const body = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, errorText(body, res.status))
  return body as T
}

const json = (method: string, data?: unknown): RequestInit => ({
  method,
  body: data === undefined ? undefined : JSON.stringify(data),
})

export const api = {
  catalog: () => request<Catalog>('/api/catalog'),
  config: () => request<{ public_url: string }>('/api/config'),
  quote: (q: QuoteIn) => request<Quote>('/api/quote', json('POST', q)),
  createOrder: (o: OrderCreate) => request<OrderPublic>('/api/orders', json('POST', o)),
  track: (code: string, phone: string) =>
    request<OrderPublic>(`/api/orders/track?${new URLSearchParams({ code, phone })}`),
  login: (username: string, password: string) =>
    request<{ token: string; user: StaffUser }>('/api/auth/login', json('POST', { username, password })),
  // Mini App ichida: Telegram imzosi bilan parolsiz kirish (Telegram ID xodimga bog'langan bo'lsa)
  telegramLogin: () => request<{ token: string; user: StaffUser }>('/api/auth/telegram', json('POST')),
}

export function authApi(token: string) {
  return {
    me: () => request<StaffUser>('/api/auth/me', {}, token),
    logout: () => request<null>('/api/auth/logout', json('POST'), token),
    changePassword: (old_password: string, new_password: string) =>
      request<null>('/api/auth/password', json('POST', { old_password, new_password }), token),
  }
}

export function washerApi(token: string) {
  return {
    board: () => request<WasherBoard>('/api/washer/board', {}, token),
    setStatus: (id: number, status: OrderStatus) =>
      request<WasherOrder>(`/api/washer/orders/${id}/status`, json('POST', { status }), token),
  }
}

export function courierApi(token: string) {
  const post = (id: number, action: string, data?: unknown) =>
    request<CourierOrder>(`/api/courier/orders/${id}/${action}`, json('POST', data), token)
  return {
    board: () => request<CourierBoard>('/api/courier/board', {}, token),
    pickedUp: (id: number) => post(id, 'picked-up'),
    start: (id: number) => post(id, 'start'),
    giveBack: (id: number) => post(id, 'return'),
    deliver: (id: number, method?: PaymentMethod) => post(id, 'deliver', { method }),
  }
}

export function adminApi(token: string) {
  return {
    stats: () => request<Stats>('/api/admin/stats', {}, token),
    orders: (p: { status?: string; q?: string; page?: number; active_only?: boolean }) => {
      const qs = new URLSearchParams()
      if (p.status) qs.set('status', p.status)
      if (p.q) qs.set('q', p.q)
      if (p.active_only) qs.set('active_only', 'true')
      qs.set('page', String(p.page ?? 1))
      return request<OrderPage>(`/api/admin/orders?${qs}`, {}, token)
    },
    order: (id: number) => request<OrderAdmin>(`/api/admin/orders/${id}`, {}, token),
    setStatus: (id: number, status: OrderStatus, comment?: string) =>
      request<OrderAdmin>(`/api/admin/orders/${id}/status`, json('POST', { status, comment }), token),
    pay: (id: number, method: PaymentMethod) =>
      request<OrderAdmin>(`/api/admin/orders/${id}/pay`, json('POST', { method }), token),
    refund: (id: number) => request<OrderAdmin>(`/api/admin/orders/${id}/refund`, json('POST'), token),
    notify: (id: number) => request<OrderAdmin>(`/api/admin/orders/${id}/notify`, json('POST'), token),
    catalog: () => request<{ services: Service[]; garments: Garment[] }>('/api/admin/catalog', {}, token),
    createGarment: (name: string, icon: string) =>
      request<Garment>('/api/admin/garments', json('POST', { name, icon }), token),
    updateGarment: (id: number, data: Partial<Pick<Garment, 'name' | 'icon' | 'is_active'>>) =>
      request<Garment>(`/api/admin/garments/${id}`, json('PATCH', data), token),
    updateService: (id: number, data: Partial<Pick<Service, 'name' | 'turnaround_hours' | 'is_active'>>) =>
      request<Service>(`/api/admin/services/${id}`, json('PATCH', data), token),
    setPrice: (garment_id: number, service_id: number, price: number | null) =>
      request<Garment>('/api/admin/prices', json('PUT', { garment_id, service_id, price }), token),
    staff: () => request<StaffUser[]>('/api/admin/staff', {}, token),
    createStaff: (data: { username: string; full_name: string; role: StaffRole; password: string; telegram_id?: number }) =>
      request<StaffUser>('/api/admin/staff', json('POST', data), token),
    updateStaff: (id: number, data: Partial<{ full_name: string; role: StaffRole; is_active: boolean; password: string; telegram_id: number | null }>) =>
      request<StaffUser>(`/api/admin/staff/${id}`, json('PATCH', data), token),
  }
}
export type AdminApi = ReturnType<typeof adminApi>
