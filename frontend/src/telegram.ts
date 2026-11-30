// Telegram Mini App ichida ochilganini aniqlash va SDK bilan ishlash

interface TgWebApp {
  initData: string
  initDataUnsafe: { user?: { id: number; first_name?: string; last_name?: string } }
  colorScheme: 'light' | 'dark'
  ready: () => void
  expand: () => void
  HapticFeedback?: { notificationOccurred: (t: 'success' | 'error' | 'warning') => void }
  isVersionAtLeast?: (v: string) => boolean
  openLink?: (url: string) => void
  downloadFile?: (p: { url: string; file_name: string }, cb?: (accepted: boolean) => void) => void
  LocationManager?: {
    isInited: boolean
    isLocationAvailable: boolean
    isAccessRequested: boolean
    isAccessGranted: boolean
    init: (cb?: () => void) => void
    getLocation: (cb: (data: { latitude: number; longitude: number } | null) => void) => void
    openSettings: () => void
  }
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TgWebApp }
  }
}

export function tg(): TgWebApp | undefined {
  const w = window.Telegram?.WebApp
  return w && w.initData ? w : undefined
}

export function telegramInitData(): string {
  return tg()?.initData ?? ''
}

export function telegramName(): string {
  const u = tg()?.initDataUnsafe.user
  return u ? [u.first_name, u.last_name].filter(Boolean).join(' ') : ''
}

export function initTelegram(): void {
  const w = tg()
  if (!w) return
  w.ready()
  w.expand()
  document.documentElement.dataset.tg = '1'
}

/** Joriy joylashuv: Telegram LocationManager (Bot API 8.0+), bo'lmasa brauzer geolokatsiyasi. */
export async function currentLocation(): Promise<{ lat: number; lng: number }> {
  const lm = tg()?.isVersionAtLeast?.('8.0') ? tg()?.LocationManager : undefined
  if (lm) {
    if (!lm.isInited) await new Promise<void>((ok) => lm.init(() => ok()))
    if (lm.isLocationAvailable) {
      if (lm.isAccessRequested && !lm.isAccessGranted) {
        lm.openSettings()
        throw new Error("Telegram sozlamalarida joylashuvga ruxsat bering yoki xaritada nuqtani bosing.")
      }
      const d = await new Promise<{ latitude: number; longitude: number } | null>((ok) => lm.getLocation(ok))
      if (d) return { lat: d.latitude, lng: d.longitude }
      throw new Error("Joylashuvga ruxsat berilmadi. Xaritada nuqtani qo'lda bosing.")
    }
  }
  if (!('geolocation' in navigator)) throw new Error("Qurilma joylashuvni aniqlay olmaydi. Xaritada nuqtani bosing.")
  return new Promise((ok, fail) =>
    navigator.geolocation.getCurrentPosition(
      (p) => ok({ lat: p.coords.latitude, lng: p.coords.longitude }),
      (e) =>
        fail(
          new Error(
            e.code === e.PERMISSION_DENIED
              ? "Joylashuvga ruxsat berilmadi. Xaritada nuqtani qo'lda bosing."
              : "Joylashuvni aniqlab bo'lmadi. Xaritada nuqtani bosing.",
          ),
        ),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    ),
  )
}

/** Faylni yuklab olish. Telegram ichida oddiy havola ishlamaydi — Telegram'ning o'z usulini ishlatamiz. */
export function downloadFile(url: string, fileName: string): void {
  const w = tg()
  if (w?.downloadFile && w.isVersionAtLeast?.('8.0')) {
    w.downloadFile({ url, file_name: fileName })
  } else if (w?.openLink) {
    w.openLink(url) // Tashqi brauzerda ochiladi va yuklab olinadi
  } else {
    const a = document.createElement('a')
    a.href = url
    a.download = fileName
    document.body.appendChild(a)
    a.click()
    a.remove()
  }
}

export function haptic(kind: 'success' | 'error'): void {
  tg()?.HapticFeedback?.notificationOccurred(kind)
}
