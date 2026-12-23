import { Link } from 'react-router-dom'

export interface Stat {
  label: string
  value: React.ReactNode
  sub?: React.ReactNode
  tone?: 'ok' | 'bad'
  to?: string
}

/** 一行并列的指标，每项一张卡片。 */
export function StatRow({ items }: { items: Stat[] }) {
  return (
    <div className="obs-stats">
      {items.map((item) => {
        const body = (
          <>
            <div className="obs-stat-label">{item.label}</div>
            <div className={`obs-stat-value ${item.tone ?? ''}`}>{item.value}</div>
            {item.sub != null && <div className="obs-stat-sub">{item.sub}</div>}
          </>
        )
        return item.to ? (
          <Link key={item.label} to={item.to} className="obs-stat">
            {body}
          </Link>
        ) : (
          <div key={item.label} className="obs-stat">
            {body}
          </div>
        )
      })}
    </div>
  )
}
