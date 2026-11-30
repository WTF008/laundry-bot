import type { OrderStatus, StaffRole } from './api'

export const money = (v: number) => `${v.toLocaleString('ru-RU').replace(/,/g, ' ')} so'm`

const dtf = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Tashkent',
})
export const dateTime = (iso: string) => dtf.format(new Date(iso))

export function hoursLabel(h: number): string {
  if (h < 24) return `${h} soat`
  const d = Math.floor(h / 24)
  const r = h % 24
  return r ? `${d} kun ${r} soat` : `${d} kun`
}

export const STATUS_LABEL: Record<OrderStatus, string> = {
  accepted: 'Qabul qilindi',
  in_progress: 'Yuvilmoqda',
  ready: 'Tayyor',
  completed: 'Topshirildi',
  cancelled: 'Bekor qilindi',
}

// Admin tugmalari uchun — harakat nomi
export const ACTION_LABEL: Record<OrderStatus, string> = {
  accepted: 'Qabul qilish',
  in_progress: 'Yuvishni boshlash',
  ready: 'Tayyor — mijozga xabar berish',
  completed: 'Mijozga topshirish',
  cancelled: 'Bekor qilish',
}

export const FLOW: OrderStatus[] = ['accepted', 'in_progress', 'ready', 'completed']

// Telefonni yozish paytida formatlash: +998 90 123 45 67
export function formatPhone(raw: string): string {
  let d = raw.replace(/\D/g, '')
  if (d.startsWith('998')) d = d.slice(3)
  d = d.slice(0, 9)
  const parts = [d.slice(0, 2), d.slice(2, 5), d.slice(5, 7), d.slice(7, 9)].filter(Boolean)
  return '+998' + (parts.length ? ' ' + parts.join(' ') : '')
}

export const phoneComplete = (v: string) => v.replace(/\D/g, '').length === 12

export function storage(key: string): string {
  try {
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}
export function store(key: string, value: string): void {
  try {
    if (value) localStorage.setItem(key, value)
    else localStorage.removeItem(key)
  } catch {
    /* brauzer xotirasi yopiq bo'lishi mumkin */
  }
}

export const ROLE_LABEL: Record<StaffRole, string> = {
  admin: 'Admin',
  washer: 'Kir yuvuvchi',
  courier: 'Kuryer',
}
