import { Alert } from 'antd'

export type Verification = {
  checks: { index: number; supported: boolean; reason: string }[]
  missing: string[]
  /** 未通过的全部原因，含数值重算与适用范围核对；旧记录没有此字段 */
  issues?: string[]
}
export type Recalculation = {
  steps: { meaning: string; expression: string; value: number }[]
}

type Props = { verification?: Verification; numbers?: Recalculation }

const lineStyle = { justifyContent: 'flex-start' } as const

export default function VerificationReport({ verification, numbers }: Props) {
  // 已按句或按缺失项展示过的原因不再重复
  const shown = new Set([
    ...(verification?.missing ?? []),
    ...(verification?.checks ?? []).map((c) => c.reason),
  ])
  const others = (verification?.issues ?? []).filter((m) => !shown.has(m))
  return (
    <>
      {!!numbers?.steps.length && (
        <section className="obs-section">
          <h3 className="obs-sec-title">独立重算</h3>
          {numbers.steps.map((s, i) => (
            <div key={i} className="obs-line" style={lineStyle}>
              <span>{s.meaning}</span>
              <span>
                {s.expression} = {s.value.toLocaleString('zh-CN')}
              </span>
            </div>
          ))}
        </section>
      )}
      {verification && (
        <section className="obs-section">
          <h3 className="obs-sec-title">逐句核验</h3>
          {verification.checks.map((c) => (
            <div key={c.index} className="obs-line" style={lineStyle}>
              <span className={`obs-status ${c.supported ? 'ok' : 'bad'}`}>第 {c.index} 句</span>
              <span>{c.reason}</span>
            </div>
          ))}
          {verification.missing.map((m) => (
            <Alert
              key={m}
              type="warning"
              title={`问题中这部分没有答到：${m}`}
              style={{ marginTop: 8 }}
            />
          ))}
          {others.map((m) => (
            <Alert key={m} type="warning" title={m} style={{ marginTop: 8 }} />
          ))}
        </section>
      )}
    </>
  )
}
