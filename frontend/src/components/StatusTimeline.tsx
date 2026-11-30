import type { History, OrderStatus } from '../api'
import { FLOW, STATUS_LABEL, dateTime } from '../format'

interface Props {
  status: OrderStatus
  history: History[]
}

/** Asosiy bosqichlar (qabul → yuvish → tayyor → topshirildi). Bekor qilinsa, alohida ko'rsatiladi. */
export default function StatusTimeline({ status, history }: Props) {
  const reachedAt = (s: OrderStatus) => history.find((h) => h.to_status === s && h.from_status !== s)?.created_at

  if (status === 'cancelled') {
    const at = reachedAt('cancelled')
    return (
      <div className="cancelled-banner">
        <strong>Buyurtma bekor qilingan</strong>
        {at && <span>{dateTime(at)}</span>}
      </div>
    )
  }

  const current = FLOW.indexOf(status)
  return (
    <ol className="timeline">
      {FLOW.map((s, i) => {
        const at = reachedAt(s)
        const state = i < current ? 'done' : i === current ? 'current' : 'todo'
        return (
          <li key={s} className={state}>
            <span className="dot" aria-hidden>
              {state === 'done' ? '✓' : i + 1}
            </span>
            <span className="label">{STATUS_LABEL[s]}</span>
            <span className="time">{at ? dateTime(at) : ''}</span>
          </li>
        )
      })}
    </ol>
  )
}
