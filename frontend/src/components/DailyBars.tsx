import { Tooltip } from 'antd'

export interface Day {
  date: string
  count: number
  tokens: number
}

const label = (date: string) => `${Number(date.slice(5, 7))} 月 ${Number(date.slice(8))} 日`

/** 每日提问次数。单一序列，悬停或聚焦查看当天数值。 */
export function DailyBars({ days }: { days: Day[] }) {
  const max = Math.max(1, ...days.map((d) => d.count))
  const middle = days[Math.floor(days.length / 2)]
  return (
    <>
      <div className="obs-bars">
        {days.map((d) => {
          const text = `${label(d.date)}，${d.count} 次提问，${d.tokens.toLocaleString()} Token`
          return (
            <Tooltip key={d.date} title={text}>
              <button type="button" className={d.count ? '' : 'empty'} aria-label={text}>
                <span style={{ height: `${(d.count / max) * 100}%` }} />
              </button>
            </Tooltip>
          )
        })}
      </div>
      <div className="obs-bars-axis" aria-hidden="true">
        {[days[0], middle, days.at(-1)].map((d, i) => d && <span key={i}>{label(d.date)}</span>)}
      </div>
    </>
  )
}
