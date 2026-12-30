/**
 * 评测详情页：
 * - 顶部一行指标（4 项 RAGAS、引用命中、拒答正确、耗时）
 * - 中部筛选（仅看 Bad Case + 按归因筛）
 * - 下方 items 表格（点行展开 Drawer 查看 case 详情 + 编辑归因）
 */

import { useState } from 'react'
import {
  Alert,
  App,
  Button,
  Drawer,
  Form,
  Input,
  Switch,
  Table,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Link, useParams } from 'react-router-dom'
import {
  type BadCaseCategory,
  useEvaluationItems,
  useEvaluationRun,
  useUpdateEvaluationItem,
} from '@/api/evaluation'
import type {
  AgentStep,
  CitationRead,
  EvaluationItemRead,
  QueryRouteRead,
  VerifyResultRead,
} from '@/client/types.gen'
import { StatRow } from '@/components/StatRow'
import { BadCaseCategorySelect } from '@/components/BadCaseCategorySelect'
import { BAD_CASE_CATEGORY_LABELS } from '@/utils/badCaseCategory'
import { CitationList } from '@/components/CitationList'
import { AgentStepsPanel } from '@/components/AgentStepsPanel'
import { QueryRoutePanel } from '@/components/QueryRoutePanel'
import { TraceIdPanel } from '@/components/TraceIdPanel'

function pct(v: number | null | undefined) {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(1)}%`
}

function seconds(ms: number | null | undefined) {
  return ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`
}

function yesNo(v: boolean | null | undefined) {
  return v == null ? '—' : v ? '是' : '否'
}

/** 只有“否”代表有问题的列才用红点。 */
function passed(v: boolean | null | undefined) {
  if (v == null) return '—'
  return <span className={`obs-status ${v ? 'ok' : 'bad'}`}>{v ? '是' : '否'}</span>
}

export function EvaluationDetailPage() {
  const { id: runId } = useParams<{ id: string }>()
  const { data: run } = useEvaluationRun(runId)

  const [page, setPage] = useState(1)
  const pageSize = 20
  const [badCaseOnly, setBadCaseOnly] = useState(false)
  const [category, setCategory] = useState<BadCaseCategory | null>(null)
  const { data: items, isLoading } = useEvaluationItems(runId, {
    page,
    pageSize,
    badCaseOnly,
    category,
  })

  const [activeItem, setActiveItem] = useState<EvaluationItemRead | null>(null)

  const columns: ColumnsType<EvaluationItemRead> = [
    { title: '编号', dataIndex: 'case_id', width: 100 },
    {
      title: '问题',
      dataIndex: 'question',
      ellipsis: true,
    },
    {
      title: '应拒答',
      dataIndex: 'should_refuse',
      width: 80,
      render: yesNo,
    },
    {
      title: '实际拒答',
      dataIndex: 'actual_refused',
      width: 90,
      render: yesNo,
    },
    {
      title: '拒答正确',
      dataIndex: 'refusal_correct',
      width: 90,
      render: passed,
    },
    {
      title: '引用命中',
      dataIndex: 'citation_hit',
      width: 90,
      render: passed,
    },
    { title: '忠于原文', dataIndex: 'faithfulness', width: 80, render: pct },
    { title: '切题', dataIndex: 'answer_relevancy', width: 80, render: pct },
    { title: '检索精度', dataIndex: 'context_precision', width: 80, render: pct },
    { title: '检索召回', dataIndex: 'context_recall', width: 80, render: pct },
    {
      title: '问题原因',
      width: 160,
      render: (_, record) => {
        if (!record.is_bad_case) return <span className="obs-sec-note">无</span>
        const label = record.bad_case_category
          ? BAD_CASE_CATEGORY_LABELS[record.bad_case_category]
          : '未标记'
        return <span className="obs-status bad">{label}</span>
      },
    },
  ]

  return (
    <div>
      <Link to="/evaluation" className="obs-back">
        返回历史评测
      </Link>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>{run?.name ?? '加载中'}</h1>
          {run && (
            <span>
              评测集 {run.dataset_name}，{run.dataset_size} 题
              {run.status === 'running' &&
                `，正在运行 ${run.progress_completed}/${run.progress_total}`}
            </span>
          )}
        </div>
      </div>

      {run?.status === 'failed' && (
        <Alert
          type="error"
          showIcon
          title="评测执行失败"
          description={run.error_message ?? '未知错误'}
          style={{ marginBottom: 16 }}
        />
      )}

      <StatRow
        items={[
          { label: '忠于原文', value: pct(run?.faithfulness), sub: '回答有引用支撑' },
          { label: '切题程度', value: pct(run?.answer_relevancy), sub: '回答与问题相关' },
          { label: '检索精度', value: pct(run?.context_precision), sub: '检索到的内容有用' },
          { label: '检索召回', value: pct(run?.context_recall), sub: '关键信息被检索到' },
          { label: '引用命中', value: pct(run?.citation_hit_rate), sub: '不含拒答的题' },
          { label: '拒答正确', value: pct(run?.refusal_accuracy), sub: '该拒答时才拒答' },
          { label: '平均耗时', value: seconds(run?.avg_latency_ms) },
          {
            label: '首字延迟',
            value: seconds(run?.avg_first_token_latency_ms),
            sub: '不含拒答的题',
          },
        ]}
      />

      <div className="obs-toolbar">
        <label>
          <Switch
            size="small"
            checked={badCaseOnly}
            onChange={(v) => {
              setBadCaseOnly(v)
              setPage(1)
            }}
          />{' '}
          只看有问题的题
        </label>
        <BadCaseCategorySelect
          value={category}
          onChange={(v) => {
            setCategory(v)
            setPage(1)
          }}
        />
      </div>

      <Table
        rowKey="id"
        loading={isLoading}
        columns={columns}
        dataSource={items?.items ?? []}
        onRow={(record) => ({
          onClick: () => setActiveItem(record),
          style: { cursor: 'pointer' },
        })}
        pagination={{
          current: page,
          pageSize,
          total: items?.total ?? 0,
          onChange: (p) => setPage(p),
          showSizeChanger: false,
        }}
        scroll={{ x: 1200 }}
      />

      <ItemDetailDrawer
        // item 切换时整个 Drawer 重新挂载，编辑态用 lazy init 一次性根据 item 初始化
        key={activeItem?.id ?? 'none'}
        runId={runId ?? ''}
        item={activeItem}
        onClose={() => setActiveItem(null)}
      />
    </div>
  )
}

function ItemDetailDrawer({
  runId,
  item,
  onClose,
}: {
  runId: string
  item: EvaluationItemRead | null
  onClose: () => void
}) {
  const { message } = App.useApp()
  const mutation = useUpdateEvaluationItem(runId)
  // 父组件用 key={item.id} 让 Drawer 在 item 切换时重新挂载，
  // 因此这里 lazy init 一次拿到当前 item 的值即可，不需要 effect 同步
  const [note, setNote] = useState(() => item?.bad_case_note ?? '')
  const [editedCategory, setEditedCategory] = useState<BadCaseCategory | null>(
    () => item?.bad_case_category ?? null,
  )
  const [editedIsBadCase, setEditedIsBadCase] = useState(() => item?.is_bad_case ?? false)

  const citations = (item?.citations ?? []) as unknown as CitationRead[]
  const queryRoute = item?.query_route as unknown as QueryRouteRead | null
  const agentSteps = (item?.agent_steps ?? null) as unknown as AgentStep[] | null
  const verifyResult = item?.verify_result as unknown as VerifyResultRead | null

  return (
    <Drawer
      open={Boolean(item)}
      onClose={onClose}
      title={item ? `题目 ${item.case_id}` : ''}
      size={720}
      destroyOnHidden
    >
      {item && (
        <div>
          <h2 style={{ margin: '0 0 8px', fontSize: 18, fontWeight: 600 }}>{item.question}</h2>
          <div className="obs-sec-note">
            {[item.should_refuse && '应当拒答', ...(item.tags ?? [])].filter(Boolean).join('，')}
          </div>

          <section className="obs-section">
            <h3 className="obs-sec-title">标准答案</h3>
            <p>{item.expected_answer || '无'}</p>
            <dl className="obs-facts">
              <dt>应引用的文档</dt>
              <dd>{(item.expected_document_names ?? []).join('、') || '无'}</dd>
              <dt>应出现的关键词</dt>
              <dd>{(item.expected_keywords ?? []).join('、') || '无'}</dd>
            </dl>
          </section>

          <section className="obs-section">
            <h3 className="obs-sec-title">实际回答</h3>
            {item.error_message ? (
              <Alert type="error" title="运行出错" description={item.error_message} />
            ) : (
              <p style={{ whiteSpace: 'pre-wrap', lineHeight: 1.8 }}>{item.actual_answer || '无'}</p>
            )}
            {agentSteps && agentSteps.length > 0 && <AgentStepsPanel steps={agentSteps} />}
            {queryRoute && <QueryRoutePanel queryRoute={queryRoute} />}
            <div className="obs-reply-meta" style={{ margin: '10px 0 14px' }}>
              {item.actual_refused && <span className="warn">已拒答</span>}
              {verifyResult && (
                <span className={verifyResult.verified ? 'ok' : 'warn'}>
                  {verifyResult.verified ? '已逐句核验' : '核验未通过'}
                  {verifyResult.reason ? `：${verifyResult.reason}` : ''}
                </span>
              )}
              <span>总耗时 {seconds(item.latency_ms)}</span>
              <span>首字 {seconds(item.first_token_latency_ms)}</span>
              <TraceIdPanel traceId={item.trace_id} />
            </div>
            <CitationList citations={citations} />
          </section>

          <section className="obs-section">
            <h3 className="obs-sec-title" style={{ marginBottom: 12 }}>
              得分
            </h3>
            <dl className="obs-facts">
              <dt>忠于原文</dt>
              <dd>{pct(item.faithfulness)}</dd>
              <dt>切题程度</dt>
              <dd>{pct(item.answer_relevancy)}</dd>
              <dt>检索精度</dt>
              <dd>{pct(item.context_precision)}</dd>
              <dt>检索召回</dt>
              <dd>{pct(item.context_recall)}</dd>
              <dt>引用命中</dt>
              <dd>{passed(item.citation_hit)}</dd>
              <dt>拒答正确</dt>
              <dd>{passed(item.refusal_correct)}</dd>
            </dl>
          </section>

          <section className="obs-section">
            <h3 className="obs-sec-title" style={{ marginBottom: 12 }}>
              标记问题
            </h3>
            <Form layout="vertical">
              <Form.Item label="这道题有问题">
                <Switch
                  checked={editedIsBadCase}
                  onChange={(v) => {
                    setEditedIsBadCase(v)
                    if (!v) setEditedCategory(null)
                  }}
                />
              </Form.Item>
              <Form.Item label="原因">
                <BadCaseCategorySelect
                  value={editedCategory}
                  onChange={(v) => {
                    setEditedCategory(v)
                    if (v) setEditedIsBadCase(true)
                  }}
                />
              </Form.Item>
              <Form.Item label="备注">
                <Input.TextArea
                  rows={3}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="补充说明（可选）"
                />
              </Form.Item>
              <Button
                type="primary"
                loading={mutation.isPending}
                onClick={async () => {
                  await mutation.mutateAsync({
                    itemId: item.id,
                    body: {
                      is_bad_case: editedIsBadCase,
                      bad_case_category: editedIsBadCase ? editedCategory ?? null : null,
                      bad_case_note: note || null,
                    },
                  })
                  message.success('已保存')
                }}
              >
                保存
              </Button>
            </Form>
          </section>
        </div>
      )}
    </Drawer>
  )
}
