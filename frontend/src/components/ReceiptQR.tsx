import { useEffect, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { api } from '../api'
import { downloadFile } from '../telegram'

// Ochiq manzil (WEBAPP_URL) bir marta olinadi. Admin localhost'da bo'lsa ham
// QR telefon bilan skanerlanadigan haqiqiy manzilga olib boradi.
let base: Promise<string> | null = null
function publicBase(): Promise<string> {
  base ??= api
    .config()
    .then((c) => (c.public_url || window.location.origin).replace(/\/+$/, ''))
    .catch(() => window.location.origin)
  return base
}

/** Chek ostidagi QR: skanerlansa, faqat chek ochiladi (PDF yuklab olish tugmasi bilan). */
export default function ReceiptQR({ code, phone }: { code: string; phone: string }) {
  const [root, setRoot] = useState('')
  useEffect(() => {
    let alive = true
    publicBase().then((b) => alive && setRoot(b))
    return () => {
      alive = false
    }
  }, [])

  if (!root || !phone) return null
  const qs = new URLSearchParams({ phone: phone.replace(/\D/g, '') })
  const page = `${root}/api/receipt/${encodeURIComponent(code)}?${qs}`
  const pdf = `${root}/api/receipt/${encodeURIComponent(code)}/pdf?${qs}`

  return (
    <div className="receipt-qr">
      <QRCodeSVG value={page} size={132} marginSize={1} level="M" />
      <div>
        <strong>{code}</strong>
        <p className="muted">QR kodni skanerlang — chek ochiladi.</p>
        <button type="button" className="btn sm" onClick={() => downloadFile(pdf, `chek-${code}.pdf`)}>
          ⬇ PDF yuklab olish
        </button>
      </div>
    </div>
  )
}
