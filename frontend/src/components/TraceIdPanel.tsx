import { Tooltip, Typography } from 'antd'

interface TraceIdPanelProps {
  traceId: string | null | undefined
  traceUrl?: string | null
}

/** 追踪编号，可复制；未启用 LangSmith 时不显示。 */
export function TraceIdPanel({ traceId, traceUrl }: TraceIdPanelProps) {
  if (!traceId) return null
  return (
    <span>
      <Tooltip title={traceId}>
        <Typography.Text
          type="secondary"
          copyable={{ text: traceId, tooltips: ['复制追踪编号', '已复制'] }}
          style={{ fontSize: 13 }}
        >
          追踪 {traceId.slice(0, 8)}
        </Typography.Text>
      </Tooltip>
      {traceUrl && (
        <a href={traceUrl} target="_blank" rel="noreferrer" style={{ marginLeft: 8 }}>
          在 LangSmith 查看
        </a>
      )}
    </span>
  )
}
