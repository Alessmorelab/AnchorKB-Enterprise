import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowIcon } from '@/components/icons'

/** 就一份资料提问。问题里带上书名，检索会优先找这一份。 */
export function AskDocument({ title, disabled }: { title: string; disabled?: boolean }) {
  const navigate = useNavigate()
  const [text, setText] = useState('')
  const ask = (question: string) =>
    navigate('/chat', { state: { question: `《${title}》${question}` }, viewTransition: true })

  return (
    <form
      className="obs-askdoc"
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) ask(text.trim())
      }}
    >
      <div>
        <input
          aria-label="就这份资料提问"
          placeholder="就这份资料提问"
          maxLength={2000}
          disabled={disabled}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="obs-send" aria-label="提问" disabled={disabled || !text.trim()}>
          <ArrowIcon size={17} />
        </button>
      </div>
      <button type="button" className="obs-link" disabled={disabled} onClick={() => ask('主要规定了什么？')}>
        概括主要内容
      </button>
    </form>
  )
}
