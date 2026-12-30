const KINDS: Record<string, [string, string]> = {
  pdf: ['PDF', '--obs-file-pdf'],
  docx: ['DOC', '--obs-file-doc'],
  xlsx: ['XLS', '--obs-file-xls'],
  csv: ['CSV', '--obs-file-xls'],
  pptx: ['PPT', '--obs-file-ppt'],
  md: ['MD', '--obs-muted'],
  markdown: ['MD', '--obs-muted'],
  txt: ['TXT', '--obs-muted'],
  html: ['WEB', '--obs-file-web'],
  htm: ['WEB', '--obs-file-web'],
}

/** 文件类型的小图标：折角的纸，底部是类型缩写。 */
export function FileGlyph({ name }: { name: string }) {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  const [label, color] = KINDS[ext] ?? [ext.slice(0, 3).toUpperCase(), '--obs-muted']
  return (
    <svg className="obs-glyph" width="28" height="34" viewBox="0 0 28 34" role="img" aria-label={label}>
      <path
        d="M4 1.5h14.5l8 8V30a2.5 2.5 0 0 1-2.5 2.5H4A2.5 2.5 0 0 1 1.5 30V4A2.5 2.5 0 0 1 4 1.5z"
        fill="var(--obs-surface-2)"
      />
      <path d="M18.5 1.5v6a2 2 0 0 0 2 2h6z" fill="var(--obs-shoal)" />
      <text
        x="14"
        y="26"
        textAnchor="middle"
        fontSize="8.5"
        fontWeight="700"
        letterSpacing="0.2"
        fill={`var(${color})`}
      >
        {label}
      </text>
    </svg>
  )
}
