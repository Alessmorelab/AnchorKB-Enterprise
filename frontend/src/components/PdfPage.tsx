import { useRef, useState } from 'react'

/** PDF 原页图，引用位置用荧光笔标出并自动滚动到可见处。 */
export function PdfPage({
  image,
  boxes,
  maxHeight,
  close = false,
}: {
  image: string
  boxes: number[][]
  maxHeight: string
  /** 空间很窄时直接放大到标记处，否则整页缩得看不清字 */
  close?: boolean
}) {
  const near = close ? 270 : 160
  const [zoom, setZoom] = useState(close && boxes.length > 0 ? near : 100)
  const [highlight, setHighlight] = useState(true)
  const frame = useRef<HTMLDivElement>(null)

  const locate = () => {
    const el = frame.current
    const [left, top] = boxes[0] ?? []
    if (!el || left == null || top == null) return
    el.scrollTo({
      top: top * el.scrollHeight - el.clientHeight * 0.38,
      left: left * el.scrollWidth - 16,
    })
  }

  return (
    <figure className="obs-pdf">
      <div className="obs-pdf-frame" ref={frame} style={{ maxHeight }}>
        <div style={{ width: `${zoom}%` }}>
          <img alt="PDF 原页" src={`data:image/png;base64,${image}`} onLoad={locate} />
          {highlight &&
            boxes.map(([l = 0, t = 0, r = 0, b = 0], i) => (
              <i
                key={i}
                aria-label="引用位置"
                style={{
                  left: `${l * 100}%`,
                  top: `${t * 100}%`,
                  width: `${(r - l) * 100}%`,
                  height: `${(b - t) * 100}%`,
                }}
              />
            ))}
        </div>
      </div>
      <figcaption>
        <button
          type="button"
          className="obs-link"
          onClick={() => {
            setZoom((z) => (z === 100 ? near : 100))
            requestAnimationFrame(locate)
          }}
        >
          {zoom === 100 ? '放大' : '看整页'}
        </button>
        {boxes.length > 0 ? (
          <button type="button" className="obs-link" onClick={() => setHighlight(!highlight)}>
            {highlight ? '隐藏标记' : '显示标记'}
          </button>
        ) : (
          <span>这一段没有坐标，只能显示整页</span>
        )}
      </figcaption>
    </figure>
  )
}
