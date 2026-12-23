import type React from 'react'

/** ReactMarkdown 共享的 GFM 表格 + 行内代码样式组件 */
export const gfmComponents = {
  table: (props: React.ComponentProps<'table'>) => (
    <div style={{ overflowX: 'auto', margin: '8px 0' }}>
      <table
        {...props}
        style={{
          borderCollapse: 'collapse',
          width: '100%',
          fontSize: 13,
          background: 'var(--obs-surface)',
        }}
      />
    </div>
  ),
  th: (props: React.ComponentProps<'th'>) => (
    <th
      {...props}
      style={{
        border: '1px solid var(--obs-border)',
        background: 'var(--obs-surface-2)',
        padding: '6px 10px',
        textAlign: 'left',
        fontWeight: 600,
      }}
    />
  ),
  td: (props: React.ComponentProps<'td'>) => (
    <td
      {...props}
      style={{ border: '1px solid var(--obs-border)', padding: '6px 10px', verticalAlign: 'top' }}
    />
  ),
  code: (props: React.ComponentProps<'code'>) => (
    <code
      {...props}
      style={{
        background: 'var(--obs-surface-hover)',
        padding: '1px 4px',
        borderRadius: 3,
        fontSize: '0.9em',
      }}
    />
  ),
}
