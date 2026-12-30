import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { conversationsQueryKey } from '@/api/queryKeys'
import { currentId, switchLibrary, useLibraries } from '@/api/workspace'
import { shortTitle } from '@/chart/soundings'
import { listConversations, listDocuments, listFacts } from '@/client/sdk.gen'
import { SearchIcon } from '@/components/icons'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { useUiStore } from '@/stores/uiStore'
import { ADMIN_NAV, MAIN_NAV } from './nav'

interface Item {
  key: string
  label: string
  note?: string
  run: () => void
}

/** 全局入口：直接提问，或跳到任何文档、词条、对话和页面。 */
export function CommandPalette() {
  const open = useUiStore((s) => s.paletteOpen)
  const setOpen = useUiStore((s) => s.setPalette)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen(!useUiStore.getState().paletteOpen)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [setOpen])

  return open ? createPortal(<Palette close={() => setOpen(false)} />, document.body) : null
}

function Palette({ close }: { close: () => void }) {
  const navigate = useNavigate()
  const isAdmin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const { dark, setMode } = useThemeStore()
  const { query: libraries } = useLibraries()
  const [text, setText] = useState('')
  const [keyword, setKeyword] = useState('')
  const [index, setIndex] = useState(0)
  const list = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const timer = setTimeout(() => setKeyword(text.trim()), 160)
    return () => clearTimeout(timer)
  }, [text])

  // 关闭后把焦点还给打开它的元素
  useEffect(() => {
    const opener = document.activeElement
    return () => {
      if (opener instanceof HTMLElement) opener.focus()
    }
  }, [])

  const documents = useQuery({
    queryKey: ['palette', 'documents', keyword],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await listDocuments({ query: { page_size: 5, status: 'ready', q: keyword || undefined } }))
        .data!.items,
  })
  const conversations = useQuery({
    queryKey: [...conversationsQueryKey, 'palette', keyword],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (
        await listConversations({ query: { page: 1, page_size: 8, q: keyword || undefined } })
      ).data!.items.filter((c) => c.message_count > 0),
  })
  const topics = useQuery({
    queryKey: ['knowledge', 'palette', keyword],
    enabled: keyword.length >= 2,
    queryFn: async () => {
      const rows = (await listFacts({ query: { q: keyword, page: 1 } })).data!.items
      return [...new Set(rows.map((f) => f.subject))].slice(0, 4)
    },
  })

  const groups = useMemo(() => {
    const go = (to: string, state?: unknown) => () => {
      close()
      navigate(to, { state, viewTransition: true })
    }
    const word = text.trim()
    const hit = (...parts: (string | undefined)[]) =>
      !word || parts.join(' ').toLowerCase().includes(word.toLowerCase())
    const pages = [...MAIN_NAV, ...(isAdmin ? ADMIN_NAV.flatMap((g) => g.items) : [])]
    const out: { title: string; items: Item[] }[] = []
    if (word) {
      out.push({
        title: '提问',
        items: [
          { key: 'ask', label: word, note: '在资料里找答案', run: go('/chat', { question: word }) },
        ],
      })
    }
    out.push({
      title: word ? '文档' : '最近更新的文档',
      items: (documents.data ?? []).map((d) => ({
        key: `doc-${d.id}`,
        label: shortTitle(d.name, 40),
        note: d.permission_tags?.length ? d.permission_tags.join('、') : undefined,
        run: go(`/documents/${d.id}`),
      })),
    })
    if (word) {
      out.push({
        title: '词条',
        items: (topics.data ?? []).map((t) => ({
          key: `topic-${t}`,
          label: t,
          run: go(`/knowledge?topic=${encodeURIComponent(t)}`),
        })),
      })
    }
    out.push({
      title: word ? '对话' : '最近的对话',
      items: (conversations.data ?? []).slice(0, 4).map((c) => ({
        key: `chat-${c.id}`,
        label: c.title,
        run: go('/chat', { conversationId: c.id }),
      })),
    })
    out.push({
      title: '前往',
      items: pages
        .filter((p) => hit(p.label, p.words))
        .map((p) => ({ key: p.to, label: p.label, run: go(p.to) })),
    })
    out.push({
      title: '切换',
      items: [
        ...(libraries.data ?? [])
          .filter((k) => !k.archived && k.id !== currentId && hit(k.name, '知识库'))
          .map((k) => ({
            key: `library-${k.id}`,
            label: k.name,
            note: '知识库',
            run: () => switchLibrary(k.id),
          })),
        ...(hit('外观 主题 深色 浅色 夜间')
          ? [
              {
                key: 'theme',
                label: dark ? '换成浅色' : '换成深色',
                note: '外观',
                run: () => {
                  setMode(dark ? 'light' : 'dark')
                  close()
                },
              },
            ]
          : []),
      ],
    })
    return out.filter((g) => g.items.length > 0)
  }, [
    text,
    documents.data,
    topics.data,
    conversations.data,
    libraries.data,
    isAdmin,
    dark,
    close,
    navigate,
    setMode,
  ])

  const flat = groups.flatMap((g) => g.items)
  const active = Math.min(index, flat.length - 1)

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : -1
      setIndex((active + step + flat.length) % Math.max(1, flat.length))
    } else if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
      e.preventDefault()
      flat[active]?.run()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'Tab') {
      e.preventDefault()
    }
  }

  return (
    <div className="obs-palette-scrim" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="obs-palette" role="dialog" aria-modal="true" aria-label="搜索或提问">
        <div className="obs-palette-input">
          <SearchIcon />
          <input
            autoFocus
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            aria-activedescendant={flat[active] ? `palette-${active}` : undefined}
            aria-label="搜索或提问"
            placeholder="直接提问，或搜索文档、词条、对话"
            maxLength={400}
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setIndex(0)
            }}
            onKeyDown={onKeyDown}
          />
          <kbd>esc</kbd>
        </div>
        <div className="obs-palette-list" id="palette-list" role="listbox" ref={list}>
          {groups.map((group) => (
            <div key={group.title} role="group" aria-label={group.title}>
              <div className="obs-palette-title">{group.title}</div>
              {group.items.map((item) => {
                const at = flat.indexOf(item)
                return (
                  <div
                    key={item.key}
                    id={`palette-${at}`}
                    role="option"
                    aria-selected={at === active}
                    className="obs-palette-item"
                    onMouseMove={() => at !== active && setIndex(at)}
                    onClick={item.run}
                  >
                    <span>{item.label}</span>
                    {item.note && <small>{item.note}</small>}
                    {at === active && <kbd>↵</kbd>}
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
