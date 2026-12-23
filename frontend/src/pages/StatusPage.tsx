import { Alert, Button, Skeleton } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { useQuery } from '@tanstack/react-query'
import { getSystemStatus } from '@/client/sdk.gen'

const keep = (days: number | undefined) => (days ? `${days} 天` : '永久')

export function StatusPage() {
  const query = useQuery({
    queryKey: ['system-status'],
    queryFn: async () => (await getSystemStatus()).data!,
    refetchInterval: 30_000,
    staleTime: 0,
  })
  const d = query.data
  const down = d?.components.filter((c) => c.state !== 'ok') ?? []
  const todo = d?.checks.filter((c) => !c.ok) ?? []

  return (
    <div className="obs-settings">
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>系统状态</h1>
          <span>
            {!d
              ? '正在检查'
              : down.length
                ? `${down.map((c) => c.name).join('、')}出现异常`
                : '所有服务运行正常'}
          </span>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={query.isFetching}
          onClick={() => query.refetch()}
        >
          重新检查
        </Button>
      </div>

      {query.isError && !d ? (
        <Alert type="error" title="状态读取失败，请查看服务日志" />
      ) : !d ? (
        <Skeleton active />
      ) : (
        <>
          <div className="obs-group-title">服务</div>
          <div className="obs-group">
            {d.components.map((c) => (
              <div key={c.name} className="obs-group-row">
                <div>
                  {c.name}
                  <small>{c.detail}</small>
                </div>
                <span className={`obs-status ${c.state === 'ok' ? 'ok' : 'bad'}`}>
                  {c.state === 'ok' ? '正常' : '异常'}
                </span>
              </div>
            ))}
            <div className="obs-group-row">
              <div>
                文档处理队列
                <small>
                  {d.queue.failed_today > 0
                    ? `最近 24 小时有 ${d.queue.failed_today} 个任务失败，可在文档页重试`
                    : '最近 24 小时没有失败的任务'}
                </small>
              </div>
              <span className="obs-sec-note">
                处理中 {d.queue.running}，排队 {d.queue.waiting}
              </span>
            </div>
          </div>

          <div className="obs-group-title">
            上线检查{todo.length > 0 && `，还有 ${todo.length} 项`}
          </div>
          <div className="obs-group">
            {d.checks.map((c) => (
              <div key={c.name} className="obs-group-row">
                <div>
                  {c.name}
                  <small>{c.detail}</small>
                </div>
                <span className={`obs-status ${c.ok ? 'ok' : 'warn'}`}>
                  {c.ok ? '通过' : '建议处理'}
                </span>
              </div>
            ))}
          </div>

          <div className="obs-group-title">数据保留</div>
          <div className="obs-group">
            <div className="obs-group-row">
              对话记录<span className="obs-sec-note">{keep(d.retention.conversations)}</span>
            </div>
            <div className="obs-group-row">
              用量明细<span className="obs-sec-note">{keep(d.retention.traces)}</span>
            </div>
            <div className="obs-group-row">
              操作日志<span className="obs-sec-note">{keep(d.retention.audit)}</span>
            </div>
          </div>
          <p className="obs-group-note">
            保留时间在服务器的 .env 中设置，到期后自动删除。共 {d.users} 个账号，数据库版本{' '}
            {d.schema_version}。
          </p>
        </>
      )}
    </div>
  )
}
