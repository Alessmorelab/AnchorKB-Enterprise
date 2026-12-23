import { useState } from 'react'
import { DownOutlined, RightOutlined } from '@ant-design/icons'
import type { AgentStep } from '@/client/types.gen'

type Tone = 'ok' | 'warn' | 'bad' | ''

const TOOL_LABELS: Record<string, string> = {
  hybrid_search: '混合检索',
  calculate: '计算',
  global_summary: '全局社区摘要',
  graph_traverse: '图谱遍历',
  wiki_lookup: '词条查询',
}

const INTERNAL_NAMES: Record<string, string> = { ...TOOL_LABELS, route_query: '问题分类' }

/** 后端的观察文本里带有工具的内部名称，换成界面上的叫法。 */
function readable(text: string) {
  return text.replace(/\b[a-z]+_[a-z]+\b/g, (name) => INTERNAL_NAMES[name] ?? name)
}

function describe(step: AgentStep): { label: string; tone: Tone } {
  const base = describeAction(step)
  return step.status === 'error' ? { label: `${base.label} · 未成功`, tone: 'bad' } : base
}

function describeAction(step: AgentStep): { label: string; tone: Tone } {
  switch (step.action) {
    case 'plan':
      return { label: '任务规划', tone: '' }
    case 'calculate':
      return { label: '计算', tone: '' }
    case 'tool_call':
      return { label: TOOL_LABELS[step.tool ?? ''] ?? '混合检索', tone: '' }
    case 'reflect':
      return { label: '检查证据是否够用', tone: '' }
    case 'repair':
      return { label: '核验未通过，修改回答', tone: 'warn' }
    case 'synthesize':
      return { label: '逐句核验通过', tone: 'ok' }
    case 'proceed':
      return step.sufficient === false
        ? { label: '按现有证据作答', tone: 'warn' }
        : { label: '证据充分', tone: 'ok' }
    case 'refuse':
      return { label: '拒答', tone: 'warn' }
    case 'rewrite_query':
      return { label: '改写查询', tone: '' }
    case 'switch_route':
      return { label: '切换检索策略', tone: '' }
    default:
      return { label: '初始检索', tone: '' }
  }
}

function coverage(step: AgentStep): string | null {
  if (step.sufficient == null) return null
  if (step.sufficient) return step.action === 'proceed' ? null : '覆盖充分'
  return step.action === 'proceed' ? '覆盖未确认' : '继续补齐'
}

const HIDE_QUERY = new Set(['plan', 'proceed', 'synthesize'])

interface AgentStepsPanelProps {
  steps: AgentStep[]
  isStreaming?: boolean
}

export function AgentStepsPanel({ steps, isStreaming = false }: AgentStepsPanelProps) {
  const [manualOpen, setManualOpen] = useState<boolean | null>(null)

  if (steps.length === 0) return null
  if (!isStreaming && steps.length === 1 && steps[0]?.action === 'initial') return null

  const expanded = manualOpen ?? isStreaming
  const toolCalls = steps.filter((s) => s.action === 'tool_call' || s.action === 'calculate').length
  const totalMs = steps.reduce((acc, s) => acc + (s.duration_ms ?? 0), 0)
  const latest = steps[steps.length - 1]
  const summary = [
    `${steps.length} 步`,
    toolCalls > 0 && `${toolCalls} 次工具调用`,
    totalMs > 0 && `${(totalMs / 1000).toFixed(1)}s`,
  ]
    .filter(Boolean)
    .join('，')

  return (
    <div className="obs-agent-box">
      <button
        type="button"
        className="obs-agent-head"
        aria-expanded={expanded}
        onClick={() => setManualOpen(!expanded)}
      >
        {isStreaming && <span className="obs-agent-pulse" />}
        <span>
          {isStreaming && latest ? `处理中，已完成 ${steps.length} 步，最近一步：${describe(latest).label}` : `处理过程：${summary}`}
        </span>
        {expanded ? <DownOutlined /> : <RightOutlined />}
      </button>

      {expanded && (
        <ol className="obs-agent-timeline">
          {steps.map((step, index) => {
            const { label, tone } = describe(step)
            const notes = [
              step.new_chunks != null &&
                step.action === 'tool_call' &&
                step.status !== 'error' &&
                `${step.new_chunks} 条新证据`,
              coverage(step),
            ].filter(Boolean)
            return (
              <li
                key={`${step.round}-${step.action}-${step.tool ?? 'x'}-${index}`}
                className={`obs-agent-step ${tone}`}
              >
                <div className="obs-agent-step-head">
                  <span>
                    <strong>{label}</strong>
                    {notes.length > 0 && `，${notes.join('，')}`}
                  </span>
                  {step.duration_ms && step.duration_ms >= 50 ? (
                    <span className="obs-agent-step-meta">
                      {(step.duration_ms / 1000).toFixed(1)}s
                    </span>
                  ) : null}
                </div>
                {step.query && !HIDE_QUERY.has(step.action) && (
                  <div className="obs-agent-query">{step.query}</div>
                )}
                {step.sub_goals && step.sub_goals.length > 0 && (
                  <ol className="obs-agent-goals">
                    {step.sub_goals.map((goal) => (
                      <li key={goal}>{goal}</li>
                    ))}
                  </ol>
                )}
                {(step.thought || step.reason) && <div>{readable(step.thought || step.reason || '')}</div>}
                {step.observation && <div className="obs-agent-obs">{readable(step.observation)}</div>}
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}
