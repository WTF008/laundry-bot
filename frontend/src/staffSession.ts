import { api, type StaffUser } from './api'
import { storage, store } from './format'
import { tg } from './telegram'

export interface StaffSession {
  token: string
  user: StaffUser
}

export function loadSession(): StaffSession | null {
  try {
    return JSON.parse(storage('ls_staff')) as StaffSession
  } catch {
    return null
  }
}

export function saveSession(s: StaffSession | null): void {
  store('ls_staff', s ? JSON.stringify(s) : '')
}

let attempt: Promise<StaffSession | null> | null = null

/** Telegram Mini App ichida: Telegram ID xodimga bog'langan bo'lsa — parolsiz kirish (bir marta urinadi). */
export function telegramStaffLogin(): Promise<StaffSession | null> {
  if (!tg()) return Promise.resolve(null)
  attempt ??= api
    .telegramLogin()
    .then((s) => {
      saveSession(s)
      return s
    })
    .catch(() => null)
  return attempt
}
