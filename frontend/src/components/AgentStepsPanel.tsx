import { useState } from 'react'
import { Space, Tag } from 'antd'
import {
  ApartmentOutlined,
  BookOutlined,
  CalculatorOutlined,
  CheckCircleOutlined,
  CompassOutlined,
  DownOutlined,
  RightOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  SyncOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import type { AgentStep } from '@/client/types.gen'

interface StepMeta {
  color: string
  tone: string
  label: string
  icon: React.ReactNode
}

function getStepMeta(step: AgentStep): StepMeta {
  if (step.action === 'plan') {
    return {
      color: 'purple',
      tone: 'tone-purple',
      label: '任务规划',
      icon: <CompassOutlined />,
    }
  }
  if (step.action === 'calculate' || step.tool === 'calculate') {
    return {
      color: 'gold',
      tone: 'tone-amber',
      label: '沙箱计算',
      icon: <CalculatorOutlined />,
    }
  }
  if (step.action === 'tool_call') {
    if (step.tool === 'global_summary') {
      return {
        color: 'geekblue',
        tone: 'tone-purple',
        label: '全局社区摘要',
        icon: <CompassOutlined />,
      }
    }
    if (step.tool === 'graph_traverse') {
      return {
        color: 'cyan',
        tone: 'tone-cyan',
        label: '图谱遍历',
        icon: <ApartmentOutlined />,
      }
    }
    if (step.tool === 'wiki_lookup') {
      return {
        color: 'magenta',
        tone: 'tone-purple',
        label: 'Wiki 冲突感知',
        icon: <BookOutlined />,
      }
    }
    return {
      color: 'blue',
      tone: 'tone-cyan',
      label: '混合检索',
      icon: <SearchOutlined />,
    }
  }
  if (step.action === 'reflect') {
    return {
      color: 'orange',
      tone: 'tone-amber',
      label: '语义反思',
      icon: <SyncOutlined />,
    }
  }
  if (step.action === 'repair') {
    return {
      color: 'warning',
      tone: 'tone-amber',
      label: '核验自修复',
      icon: <WarningOutlined />,
    }
  }
  if (step.action === 'synthesize') {
    return {
      color: 'success',
      tone: '',
      label: '句级核验通过',
      icon: <SafetyCertificateOutlined />,
    }
  }
  if (step.action === 'proceed') {
    return {
      color: 'green',
      tone: '',
      label: '证据充分',
      icon: <CheckCircleOutlined />,
    }
  }
  if (step.action === 'refuse') {
    return {
      color: 'error',
      tone: 'tone-red',
      label: '诚实拒答',
      icon: <WarningOutlined />,
    }
  }
  if (step.action === 'rewrite_query') {
    return { color: 'blue', tone: 'tone-cyan', label: '改写查询', icon: <SearchOutlined /> }
  }
  if (step.action === 'switch_route') {
    return { color: 'purple', tone: 'tone-purple', label: '切换策略', icon: <CompassOutlined /> }
  }
  return { color: 'default', tone: '', label: '初始检索', icon: <SearchOutlined /> }
}

interface AgentStepsPanelProps {
  steps: AgentStep[]
  isStreaming?: boolean
}

export function AgentStepsPanel({ steps, isStreaming = false }: AgentStepsPanelProps) {
  const [manualOpen, setManualOpen] = useState<boolean | null>(null)

  if (steps.length === 0) return null
  if (!isStreaming && steps.length === 1 && steps[0]?.action === 'initial') return null

  const expanded = manualOpen ?? (isStreaming || steps.some((s) => s.action === 'repair'))
  const toolCalls = steps.filter(
    (s) => s.action === 'tool_call' || s.action === 'calculate',
  ).length
  const totalMs = steps.reduce((acc, s) => acc + (s.duration_ms ?? 0), 0)
  const poolSize = [...steps].reverse().find((s) => s.pool_size != null)?.pool_size
  const latest = steps[steps.length - 1]
  const latestMeta = latest ? getStepMeta(latest) : null

  return (
    <div className={`obs-agent-box${isStreaming ? ' streaming' : ''}`}>
      <button
        type="button"
        className="obs-agent-head"
        onClick={() => setManualOpen(!expanded)}
      >
        <div className="obs-agent-head-left">
          {isStreaming ? (
            <span className="obs-agent-pulse" />
          ) : (
            <SafetyCertificateOutlined style={{ color: 'var(--obs-emerald)' }} />
          )}
          <strong style={{ color: 'var(--obs-text-strong)' }}>
            {isStreaming ? 'Agent 实时推理执行中' : 'Agent 推理执行链'}
          </strong>
          <Tag color="geekblue" style={{ margin: 0 }}>
            {steps.length} 步{toolCalls > 0 ? ` · ${toolCalls} 次工具调用` : ''}
          </Tag>
          {poolSize != null && (
            <Tag color="cyan" style={{ margin: 0 }}>
              证据池 {poolSize} 条
            </Tag>
          )}
          {totalMs > 0 && (
            <span className="obs-agent-step-meta">{(totalMs / 1000).toFixed(2)}s</span>
          )}
          {isStreaming && latestMeta && (
            <span style={{ color: 'var(--obs-emerald)', fontSize: 12 }}>
              当前：{latestMeta.label}
            </span>
          )}
        </div>
        <span style={{ color: 'var(--obs-muted)', fontSize: 11.5 }}>
          {expanded ? <DownOutlined /> : <RightOutlined />}
        </span>
      </button>

      {expanded && (
        <div className="obs-agent-timeline">
          {steps.map((step, index) => {
            const meta = getStepMeta(step)
            return (
              <div
                key={`${step.round}-${step.action}-${step.tool ?? 'x'}-${index}`}
                className={`obs-agent-step ${meta.tone}`}
              >
                <div className="obs-agent-step-head">
                  <Space size={6} wrap>
                    <Tag color={meta.color} icon={meta.icon} style={{ margin: 0 }}>
                      R{step.round} · {meta.label}
                    </Tag>
                    {step.query &&
                      step.action !== 'plan' &&
                      step.action !== 'proceed' &&
                      step.action !== 'synthesize' && (
                        <code
                          style={{
                            fontSize: 11.5,
                            color: 'var(--obs-text-strong)',
                            background: 'var(--obs-surface)',
                            padding: '1px 6px',
                            borderRadius: 4,
                            border: '1px solid var(--obs-border)',
                          }}
                        >
                          {step.query.length > 56
                            ? `${step.query.slice(0, 56)}…`
                            : step.query}
                        </code>
                      )}
                    {step.new_chunks != null && step.action === 'tool_call' && (
                      <Tag color="green" style={{ margin: 0 }}>
                        +{step.new_chunks} 新证据
                      </Tag>
                    )}
                    {step.sufficient != null && (
                      <Tag color={step.sufficient ? 'success' : 'warning'} style={{ margin: 0 }}>
                        {step.sufficient ? '覆盖充分' : '继续补齐'}
                      </Tag>
                    )}
                  </Space>
                  <span className="obs-agent-step-meta">
                    {step.duration_ms != null && step.duration_ms > 0
                      ? `${step.duration_ms}ms`
                      : ''}
                    {step.top_score != null ? ` · score ${step.top_score}` : ''}
                  </span>
                </div>

                {step.sub_goals && step.sub_goals.length > 0 && (
                  <div className="obs-agent-goals">
                    {step.sub_goals.map((goal, idx) => (
                      <span key={idx} className="obs-agent-goal">
                        子目标 {idx + 1}：{goal}
                      </span>
                    ))}
                  </div>
                )}

                {(step.thought || step.reason) && (
                  <div className="obs-agent-thought">
                    {step.thought || step.reason}
                  </div>
                )}

                {step.observation && (
                  <div className="obs-agent-obs">{step.observation}</div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
