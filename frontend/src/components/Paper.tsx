import type { ComponentProps } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const components = {
  // 表格宽过纸面时只滚动表格
  table: (props: ComponentProps<'table'>) => (
    <div className="obs-paper-table">
      <table {...props} />
    </div>
  ),
  a: (props: ComponentProps<'a'>) => <a {...props} target="_blank" rel="noreferrer" />,
}

/** 原文纸面：沙色底、宋体，与界面自己的话区分开。 */
export function Paper({ children, className = '' }: ComponentProps<'div'>) {
  return <div className={`obs-paper ${className}`}>{children}</div>
}

export function PaperMarkdown({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
      {text}
    </ReactMarkdown>
  )
}
