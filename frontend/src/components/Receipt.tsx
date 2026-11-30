import { money } from '../format'
import ReceiptQR from './ReceiptQR'

interface Line {
  garment_name: string
  service_name: string
  quantity: number
  unit_price: number
  line_total: number
}
interface Props {
  lines: Line[]
  items_total: number
  express_fee: number
  delivery_fee: number
  total: number
  /** Berilsa — chek ostida QR kod chiqadi (kod + telefon bilan kuzatish sahifasiga) */
  qr?: { code: string; phone: string }
}

export default function Receipt({ lines, items_total, express_fee, delivery_fee, total, qr }: Props) {
  const showSub = express_fee > 0 || delivery_fee > 0
  return (
    <div className="receipt">
      <ul>
        {lines.map((l) => (
          <li key={l.garment_name + l.service_name}>
            <div>
              <div className="r-name">{l.garment_name}</div>
              <div className="r-meta">
                {l.service_name} · {l.quantity} × {money(l.unit_price)}
              </div>
            </div>
            <div className="r-sum">{money(l.line_total)}</div>
          </li>
        ))}
      </ul>
      <dl>
        {showSub && (
          <>
            <dt>Kiyimlar</dt>
            <dd>{money(items_total)}</dd>
          </>
        )}
        {express_fee > 0 && (
          <>
            <dt>Ekspress</dt>
            <dd>+{money(express_fee)}</dd>
          </>
        )}
        {delivery_fee > 0 && (
          <>
            <dt>Kuryer</dt>
            <dd>+{money(delivery_fee)}</dd>
          </>
        )}
        <dt className="total">Jami</dt>
        <dd className="total">{money(total)}</dd>
      </dl>
      {qr && <ReceiptQR code={qr.code} phone={qr.phone} />}
    </div>
  )
}
