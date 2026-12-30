import { useState } from 'react'
import type { AgentStep } from '@/client/types.gen'
import { ChevronIcon } from '@/components/icons'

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
      return { label: '拆解问题', tone: '' }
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

/** 处理过程画成一条航线，每一步是一个航点。进行中显示最新一步，完成后收成一行。 */
export function AgentStepsPanel({ steps, isStreaming = false }: AgentStepsPanelProps) {
  const [open, setOpen] = useState(false)

  if (steps.length === 0) return null
  if (!isStreaming && steps.length === 1 && steps[0]?.action === 'initial') return null

  const latest = steps[steps.length - 1]!
  const toolCalls = steps.filter((s) => s.action === 'tool_call' || s.action === 'calculate').length
  const summary = isStreaming
    ? [describe(latest).label, !HIDE_QUERY.has(latest.action) && latest.query]
        .filter(Boolean)
        .join('：')
    : [`${steps.length} 步`, toolCalls > 0 && `${toolCalls} 次工具调用`].filter(Boolean).join('，')

  return (
    <div className={`obs-track ${isStreaming ? 'under-way' : ''}`}>
      <button
        type="button"
        className="obs-track-head"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="obs-track-line" aria-hidden="true">
          {steps.map((step, i) => (
            <i key={i} className={describe(step).tone} />
          ))}
        </span>
        <span className="obs-track-text">{summary}</span>
        <ChevronIcon size={15} />
      </button>

      {open && (
        <ol className="obs-track-steps">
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
              <li key={index} className={tone}>
                <div className="obs-track-step">
                  <span>
                    <strong>{label}</strong>
                    {notes.length > 0 && `，${notes.join('，')}`}
                  </span>
                  {step.duration_ms != null && step.duration_ms >= 50 && (
                    <small>{(step.duration_ms / 1000).toFixed(1)} 秒</small>
                  )}
                </div>
                {step.query && !HIDE_QUERY.has(step.action) && <p>{step.query}</p>}
                {step.sub_goals && step.sub_goals.length > 0 && (
                  <ul>
                    {step.sub_goals.map((goal) => (
                      <li key={goal}>{goal}</li>
                    ))}
                  </ul>
                )}
                {(step.thought || step.reason) && (
                  <div>{readable(step.thought || step.reason || '')}</div>
                )}
                {step.observation && <p>{readable(step.observation)}</p>}
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}
