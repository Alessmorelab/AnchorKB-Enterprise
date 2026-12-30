import { useState } from 'react'
import { Alert, Button, Segmented, Skeleton, Table } from 'antd'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { modes, useLibraries } from '@/api/workspace'
import { getUsage } from '@/client/sdk.gen'
import { DailyBars } from '@/components/DailyBars'
import { Person } from '@/components/Person'
import { StatRow } from '@/components/StatRow'
import { formatCost, formatCount, formatSeconds, formatTime } from '@/utils/format'

const RANGES = [
  { label: '7 天', value: 7 },
  { label: '30 天', value: 30 },
  { label: '90 天', value: 90 },
]

export function UsagePage() {
  const { current } = useLibraries()
  const [days, setDays] = useState(30)
  const query = useQuery({
    queryKey: ['usage', days],
    queryFn: async () => (await getUsage({ query: { days } })).data!,
    placeholderData: keepPreviousData,
  })
  const d = query.data
  const priced = d?.costs != null

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>用量</h1>
          <span>「{current?.name}」里所有人的提问。</span>
        </div>
        <Segmented options={RANGES} value={days} onChange={setDays} />
      </div>

      {query.isError ? (
        <Alert
          type="error"
          title="用量加载失败"
          action={<Button onClick={() => query.refetch()}>重试</Button>}
        />
      ) : !d ? (
        <Skeleton active paragraph={{ rows: 8 }} />
      ) : (
        <>
          <StatRow
            items={[
              {
                label: '提问',
                value: formatCount(d.requests),
                sub: `已答 ${d.completed - d.refused}，没有依据 ${d.refused}`,
              },
              {
                label: '平均耗时',
                value: formatSeconds(d.latency),
                sub: `95% 在 ${formatSeconds(d.p95)}内`,
              },
              {
                label: 'Token',
                value: formatCount(d.tokens),
                sub: d.requests
                  ? `${((d.cache / d.requests) * 100).toFixed(0)}% 的提问直接用了缓存`
                  : undefined,
              },
              {
                label: '模型费用',
                value: formatCost(d.costs),
                sub: priced ? '按配置的单价估算' : '未配置单价',
              },
              { label: '出错或中断', value: d.failures, sub: '包括主动停止' },
            ]}
          />

          <div className="obs-usage">
            <section className="obs-section">
              <h2 className="obs-sec-title">每天的提问</h2>
              {d.requests ? (
                <DailyBars days={d.daily} />
              ) : (
                <div className="obs-empty">这段时间没有人提问。</div>
              )}
            </section>
            {d.modes.length > 0 && (
              <section className="obs-section">
                <h2 className="obs-sec-title">怎么找到答案的</h2>
                {d.modes.map((m) => (
                  <div key={m.mode} className="obs-mode">
                    <span>{modes[m.mode] ?? m.mode}</span>
                    <strong>{m.count}</strong>
                    <div className="obs-bar-track">
                      <div
                        className="obs-bar-fill"
                        style={{ width: `${(m.count / d.modes[0]!.count) * 100}%` }}
                      />
                    </div>
                    <small>平均 {formatSeconds(m.latency)}</small>
                  </div>
                ))}
              </section>
            )}
          </div>

          <h2 className="obs-sec-title" style={{ margin: '32px 0 14px' }}>
            按用户
          </h2>
          <Table
            rowKey={(r) => r.user_id ?? r.display_name}
            dataSource={d.users}
            loading={query.isPlaceholderData}
            pagination={false}
            scroll={{ x: 'max-content' }}
            locale={{ emptyText: '这段时间没有人提问' }}
            columns={[
              {
                title: '用户',
                dataIndex: 'display_name',
                render: (name: string, r) => <Person name={name} username={r.username} />,
              },
              { title: '提问', dataIndex: 'questions', align: 'right', width: 90 },
              { title: '没有依据', dataIndex: 'refused', align: 'right', width: 100 },
              {
                title: 'Token',
                dataIndex: 'tokens',
                align: 'right',
                width: 120,
                render: formatCount,
              },
              ...(priced
                ? [
                    {
                      title: '费用',
                      dataIndex: 'cost',
                      align: 'right' as const,
                      width: 110,
                      render: formatCost,
                    },
                  ]
                : []),
              {
                title: '最近一次',
                dataIndex: 'last_at',
                align: 'right',
                width: 200,
                render: (v: string) => formatTime(v),
              },
            ]}
          />
        </>
      )}
    </div>
  )
}
