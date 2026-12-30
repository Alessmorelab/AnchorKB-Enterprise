import { useState } from 'react'
import { Drawer, Input } from 'antd'
import { modes } from '@/api/workspace'
import { EvidenceButton } from '@/components/Evidence'
import VerificationReport, {
  type Recalculation,
  type Verification,
} from '@/components/VerificationReport'

type Hit = { id: string; doc: string; rank: number; sources: string[]; score: number }
type Stage = { name: string; ms: number; hits: Hit[]; error?: boolean }
export type Trace = {
  id: string
  at: string
  question: string
  mode: string
  route?: string
  cache: boolean
  latency: number
  first_ms?: number
  status: string
  refused: boolean
  tokens: number
  input: number
  output: number
  stages: Stage[]
  selected?: string[]
  verification?: Verification
  numbers?: Recalculation
}
const STAGE_LABELS: Record<string, string> = {
  normalize_query: '上下文改写',
  route_query: '意图路由',
  plan_retrieval: '检索计划',
  retrieve: '召回总计',
  observe_context: '证据检查',
  rerank: '重排',
  expand: '上下文补充',
  judge_context: '上下文判定',
  recalculate: '数值重算',
  refuse: '拒答',
  generate: '生成',
  verify: '逐句核验',
  rrf: 'RRF 融合',
  vector: '向量',
  keyword: '正文',
  title: '标题',
  graph: '图谱与词条',
}

function fmtSec(ms: number | null | undefined) {
  if (ms == null) return '—'
  return `${(ms / 1000).toFixed(2)}s`
}

/** 一次提问从检索到核验的每一步，供管理员排查。 */
export function TraceDrawer({ row, close }: { row: Trace; close: () => void }) {
  const [filter, setFilter] = useState('')
  return (
    <Drawer title="这次提问的处理过程" size="large" open onClose={close}>
      <h2 style={{ margin: '0 0 6px', fontSize: 20, fontWeight: 600 }}>{row.question}</h2>
      <p className="obs-sec-note" style={{ marginTop: 0 }}>
        {modes[row.mode] || row.mode}，总耗时 {fmtSec(row.latency)}，首次输出 {fmtSec(row.first_ms)}
        ，Token 输入 {row.input} 输出 {row.output}
        {row.cache ? '，来自缓存' : ''}
      </p>
      <Input.Search
        allowClear
        placeholder="按片段 ID 查它在每一步的排名"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        style={{ margin: '8px 0' }}
      />
      {row.stages.map((st, i) => {
        const hits = st.hits.filter((h) => h.id.includes(filter.trim()))
        return (
          <div key={i} style={{ padding: '10px 0', borderBottom: '1px solid var(--obs-border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: 'var(--obs-text-strong)' }}>
                {STAGE_LABELS[st.name] || st.name}
                {st.error && <span style={{ color: 'var(--obs-red)' }}>（失败，已跳过）</span>}
              </span>
              <span className="obs-sec-note">{fmtSec(st.ms)}</span>
            </div>
            {st.hits.length > 0 && (
              <details className="obs-disclosure" open={!!filter}>
                <summary>
                  {filter ? `${hits.length} / ` : ''}
                  {st.hits.length} 条候选
                </summary>
                {hits.map((h) => (
                  <div key={h.id} className="obs-line">
                    <span>
                      第 {h.rank} 名，{h.sources.map((x) => STAGE_LABELS[x] ?? x).join('、')}，得分{' '}
                      {h.score}
                      {row.selected?.includes(h.id) && (
                        <span style={{ color: 'var(--obs-ok)' }}>，已采用</span>
                      )}
                    </span>
                    <EvidenceButton chunkId={h.id} documentId={h.doc} />
                  </div>
                ))}
              </details>
            )}
          </div>
        )
      })}
      <VerificationReport verification={row.verification} numbers={row.numbers} />
    </Drawer>
  )
}
