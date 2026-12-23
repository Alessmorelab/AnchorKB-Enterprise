import { useRef, useState } from 'react'
import { Button, Space } from 'antd'

/** PDF 原页图，引用位置用荧光笔标出并自动滚动到可见处。 */
export function PdfPage({
  image,
  boxes,
  maxHeight,
}: {
  image: string
  boxes: number[][]
  maxHeight: string
}) {
  const [zoom, setZoom] = useState(100)
  const [highlight, setHighlight] = useState(true)
  const frame = useRef<HTMLDivElement>(null)

  const locate = () => {
    const el = frame.current
    const [left, top] = boxes[0] ?? []
    if (!el || left == null || top == null) return
    el.scrollTo({
      top: top * el.scrollHeight - el.clientHeight * 0.3,
      left: left * el.scrollWidth - 24,
    })
  }

  return (
    <>
      <Space wrap style={{ margin: '14px 0 8px' }}>
        <Button
          size="small"
          onClick={() => {
            setZoom((z) => (z === 100 ? 160 : 100))
            requestAnimationFrame(locate)
          }}
        >
          {zoom === 100 ? '放大' : '适应宽度'}
        </Button>
        {boxes.length > 0 ? (
          <Button size="small" onClick={() => setHighlight(!highlight)}>
            {highlight ? '隐藏标记' : '显示标记'}
          </Button>
        ) : (
          <span className="obs-sec-note">这一段没有坐标，只能显示整页</span>
        )}
      </Space>
      <div
        ref={frame}
        style={{ maxHeight, overflow: 'auto', border: '1px solid var(--obs-border)', borderRadius: 6 }}
      >
        <div style={{ position: 'relative', width: `${zoom}%`, background: '#fff' }}>
          <img
            alt="PDF 原页"
            src={`data:image/png;base64,${image}`}
            style={{ display: 'block', width: '100%' }}
            onLoad={locate}
          />
          {highlight &&
            boxes.map(([l = 0, t = 0, r = 0, b = 0], i) => (
              <div
                key={i}
                aria-label="引用位置"
                style={{
                  position: 'absolute',
                  left: `${l * 100}%`,
                  top: `${t * 100}%`,
                  width: `${(r - l) * 100}%`,
                  height: `${(b - t) * 100}%`,
                  background: '#f2c230',
                  mixBlendMode: 'multiply',
                  opacity: 0.55,
                  pointerEvents: 'none',
                }}
              />
            ))}
        </div>
      </div>
    </>
  )
}
