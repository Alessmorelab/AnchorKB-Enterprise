import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowIcon } from '@/components/icons'

/** 提前下载问答页，跳转时动画才不会停顿 */
const preload = () => void import('@/pages/ChatPage')

/** 首页的提问框。发送后滑到问答页底部，成为那里的输入框。 */
export function AskBox({ onStir }: { onStir?: (el: HTMLElement) => void }) {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('')
  return (
    <form
      className="obs-ask"
      onFocus={(e) => {
        preload()
        if (!e.currentTarget.contains(e.relatedTarget)) onStir?.(e.currentTarget)
      }}
      onSubmit={(e) => {
        e.preventDefault()
        const text = question.trim()
        if (text) navigate('/chat', { state: { question: text }, viewTransition: true })
      }}
    >
      <input
        aria-label="问题"
        placeholder="比如“出差住宿能报多少”"
        maxLength={4000}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
      />
      <button type="submit" className="obs-send" aria-label="提问" disabled={!question.trim()}>
        <ArrowIcon size={20} />
      </button>
    </form>
  )
}
