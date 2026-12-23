import { useState } from 'react'
import { Alert, Button, Pagination, Segmented, Skeleton } from 'antd'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { feedbackKey } from '@/api/queryKeys'
import { FEEDBACK_REASONS } from '@/chat/feedback'
import { listFeedback, resolveFeedback } from '@/client/sdk.gen'
import type { FeedbackRead } from '@/client/types.gen'
import { gfmComponents } from '@/components/markdownComponents'
import { formatTime } from '@/utils/format'

const PAGE_SIZE = 20

const VIEWS = {
  open: { label: '待处理', query: { rating: 'down', resolved: false }, empty: '没有待处理的反馈。' },
  done: { label: '已处理', query: { rating: 'down', resolved: true }, empty: '还没有处理过反馈。' },
  up: { label: '有帮助', query: { rating: 'up' }, empty: '还没有人标记“有帮助”。' },
} as const

type View = keyof typeof VIEWS

export function FeedbackPage() {
  const [view, setView] = useState<View>('open')
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: [...feedbackKey, view, page],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await listFeedback({ query: { ...VIEWS[view].query, page, page_size: PAGE_SIZE } })).data!,
  })

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>回答反馈</h1>
          <span>提问者的评价。补上缺失或过期的文档后，标为已处理。</span>
        </div>
        <Segmented<View>
          value={view}
          onChange={(v) => {
            setView(v)
            setPage(1)
          }}
          options={(Object.keys(VIEWS) as View[]).map((value) => ({
            value,
            label: VIEWS[value].label,
          }))}
        />
      </div>

      {query.isError ? (
        <Alert
          type="error"
          title="反馈加载失败"
          action={<Button onClick={() => query.refetch()}>重试</Button>}
        />
      ) : !query.data ? (
        <Skeleton active />
      ) : query.data.items.length === 0 ? (
        <div className="obs-card obs-empty" style={{ textAlign: 'center', padding: '64px 24px' }}>
          {VIEWS[view].empty}
        </div>
      ) : (
        <>
          {query.data.items.map((item) => (
            <Item key={item.message_id} item={item} />
          ))}
          <Pagination
            style={{ marginTop: 24, justifyContent: 'center' }}
            hideOnSinglePage
            current={page}
            pageSize={PAGE_SIZE}
            total={query.data.total}
            showSizeChanger={false}
            onChange={setPage}
          />
        </>
      )}
    </div>
  )
}

function Item({ item }: { item: FeedbackRead }) {
  const queryClient = useQueryClient()
  const resolved = Boolean(item.resolved_at)
  const mutation = useMutation({
    mutationFn: () =>
      resolveFeedback({ path: { message_id: item.message_id }, body: { resolved: !resolved } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: feedbackKey }),
  })

  return (
    <article className="obs-card">
      <div className="obs-sec-head">
        <h2 className="obs-sec-title">{item.question}</h2>
        {item.rating === 'down' && (
          <Button size="small" loading={mutation.isPending} onClick={() => mutation.mutate()}>
            {resolved ? '改回待处理' : '标为已处理'}
          </Button>
        )}
      </div>
      {item.rating === 'down' && (
        <p style={{ margin: '0 0 6px', lineHeight: 1.7 }}>
          <strong>
            {FEEDBACK_REASONS[item.reason as keyof typeof FEEDBACK_REASONS] ?? '没有帮助'}
          </strong>
          {item.comment && `：${item.comment}`}
        </p>
      )}
      <div className="obs-sec-note">
        {item.user}，{formatTime(item.created_at)}
      </div>
      <details className="obs-disclosure">
        <summary>查看当时的回答</summary>
        <div className="obs-disclosure-body obs-answer" style={{ fontSize: 14, paddingLeft: 0 }}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={gfmComponents}>
            {item.answer}
          </ReactMarkdown>
        </div>
      </details>
    </article>
  )
}
