import { useEffect, useMemo, useState } from 'react'
import { App, Button, Dropdown, Input, Skeleton } from 'antd'
import {
  CloseOutlined,
  DeleteOutlined,
  EditOutlined,
  EllipsisOutlined,
  FormOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { conversationsQueryKey } from '@/api/queryKeys'
import { groupByDay } from '@/chat/groupByDay'
import { deleteConversation, listConversations, renameConversation } from '@/client/sdk.gen'
import type { ConversationListItem } from '@/client/types.gen'

interface ConversationSidebarProps {
  currentId: string | null
  onSelect: (id: string) => void
  /** 当前会话被删时回调，让 ChatPage 重置当前 id 并清空 pending */
  onDeleted: (deletedId: string) => void
  onCreateNew: () => void
  isCreating?: boolean
  /** 仅窄屏显示：历史对话全屏打开时用它返回 */
  onClose: () => void
}

export function ConversationSidebar({
  currentId,
  onSelect,
  onDeleted,
  onCreateNew,
  isCreating,
  onClose,
}: ConversationSidebarProps) {
  const queryClient = useQueryClient()
  const { message, modal } = App.useApp()
  const [search, setSearch] = useState('')
  const [keyword, setKeyword] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => setKeyword(search.trim()), 300)
    return () => clearTimeout(timer)
  }, [search])

  const query = useQuery({
    queryKey: [...conversationsQueryKey, keyword],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await listConversations({ query: { page: 1, page_size: 100, q: keyword || undefined } }))
        .data!,
  })

  const refresh = () => queryClient.invalidateQueries({ queryKey: conversationsQueryKey })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteConversation({ path: { conversation_id: id } }),
    onSuccess: async (_, id) => {
      message.success('已删除')
      await refresh()
      if (id === currentId) onDeleted(id)
    },
  })

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      renameConversation({ path: { conversation_id: id }, body: { title } }),
    onSuccess: refresh,
  })

  const groups = useMemo(() => {
    // 没有提过问的对话不列出，正在使用的除外
    const items = (query.data?.items ?? []).filter((c) => c.message_count > 0 || c.id === currentId)
    return groupByDay(items, (c) => c.updated_at)
  }, [query.data, currentId])

  const askDelete = (item: ConversationListItem) =>
    modal.confirm({
      title: '删除这个对话？',
      content: '其中的消息和引用会一并删除，无法恢复。',
      okText: '删除',
      okButtonProps: { danger: true },
      onOk: () => deleteMutation.mutateAsync(item.id),
    })

  return (
    <>
      <div className="obs-threads-head">
        <Input
          allowClear
          variant="filled"
          prefix={<SearchOutlined />}
          placeholder="搜索对话"
          aria-label="搜索对话"
          maxLength={100}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Button
          type="text"
          icon={<FormOutlined />}
          aria-label="新建对话"
          title="新建对话"
          onClick={onCreateNew}
          loading={isCreating}
        />
        <Button
          type="text"
          className="obs-only-narrow"
          icon={<CloseOutlined />}
          aria-label="返回对话"
          onClick={onClose}
        />
      </div>
      <div className="obs-threads-list">
        {query.isLoading ? (
          <Skeleton active title={false} paragraph={{ rows: 4 }} style={{ padding: 10 }} />
        ) : groups.length === 0 ? (
          <div className="obs-empty" style={{ padding: 10 }}>
            {keyword ? '没有找到相关对话' : '还没有对话'}
          </div>
        ) : (
          groups.map(([label, items]) => (
            <section key={label}>
              <div className="obs-threads-day">{label}</div>
              {items.map((item) => (
                <Thread
                  key={item.id}
                  item={item}
                  active={item.id === currentId}
                  onSelect={() => onSelect(item.id)}
                  onRename={(title) => renameMutation.mutate({ id: item.id, title })}
                  onDelete={() => askDelete(item)}
                />
              ))}
            </section>
          ))
        )}
      </div>
    </>
  )
}

function Thread({
  item,
  active,
  onSelect,
  onRename,
  onDelete,
}: {
  item: ConversationListItem
  active: boolean
  onSelect: () => void
  onRename: (title: string) => void
  onDelete: () => void
}) {
  const [draft, setDraft] = useState<string | null>(null)

  function save() {
    const title = draft?.trim()
    setDraft(null)
    if (title && title !== item.title) onRename(title)
  }

  if (draft !== null) {
    return (
      <Input
        autoFocus
        aria-label="对话名称"
        maxLength={100}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onFocus={(e) => e.target.select()}
        onBlur={save}
        onPressEnter={(e) => {
          if (!e.nativeEvent.isComposing) save()
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setDraft(null)
        }}
      />
    )
  }

  return (
    <div className={`obs-thread ${active ? 'active' : ''}`}>
      <button
        type="button"
        className="obs-thread-open"
        aria-current={active || undefined}
        title={item.title}
        onClick={onSelect}
      >
        <div className="obs-thread-title">{item.title}</div>
      </button>
      <Dropdown
        trigger={['click']}
        menu={{
          items: [
            {
              key: 'rename',
              icon: <EditOutlined />,
              label: '重命名',
              onClick: () => setDraft(item.title),
            },
            {
              key: 'delete',
              icon: <DeleteOutlined />,
              label: '删除',
              danger: true,
              onClick: onDelete,
            },
          ],
        }}
      >
        <Button
          type="text"
          size="small"
          aria-label={`更多操作：${item.title}`}
          icon={<EllipsisOutlined />}
        />
      </Dropdown>
    </div>
  )
}
