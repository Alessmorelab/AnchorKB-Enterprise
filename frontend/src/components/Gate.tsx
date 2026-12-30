import type { ReactNode } from 'react'
import { SeaChart } from '@/chart/SeaChart'
import type { Sounding } from '@/chart/soundings'
import { BrandMark } from '@/components/BrandMark'

const HARBOR: Sounding[] = [
  { x: 0.1, y: 0.13, weight: 0.94, spread: 0.055 },
  { x: 0.86, y: 0.2, weight: 0.98, spread: 0.07 },
  { x: 0.13, y: 0.84, weight: 0.96, spread: 0.066 },
  { x: 0.9, y: 0.93, weight: 0.9, spread: 0.05 },
  { x: 0.55, y: 0.06, weight: 0.4, spread: 0.12 },
  { x: 0.5, y: 0.97, weight: 0.42, spread: 0.14 },
]
const MIDDLE = { x: 0.5, y: 0.52, rx: 0.36, ry: 0.27 }

/** 登录与设置新密码的外框。左侧演示一句回答怎样连到原文。 */
export function Gate({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="obs-gate">
      <section className="obs-gate-sea">
        <SeaChart points={HARBOR} calm={MIDDLE} className="obs-gate-chart" />
        <div className="obs-gate-demo">
          <h2>每句回答，都连着原文。</h2>
          <p>
            单次最长借用 7 天，到期前可以重新申请
            <span className="obs-gate-pin">
              <span className="obs-cite-pill on">1</span>
              {/* 从编号落到下方原文里被划出的那一句 */}
              <svg viewBox="0 0 200 74" aria-hidden="true">
                <path d="M199 0v22q0 12 -12 12H13q-12 0 -12 12V69" pathLength={1} />
                <circle cx="1" cy="70" r="4" />
              </svg>
            </span>
          </p>
          <blockquote className="obs-quote">
            <mark>单次借用最长七天，确需续借的，应在到期前重新申请。</mark>
            逾期未还的，暂停借用资格一个月。
          </blockquote>
        </div>
      </section>
      <section className="obs-gate-form">
        <div>
          <BrandMark size={52} />
          <h1>{title}</h1>
          {children}
        </div>
      </section>
    </div>
  )
}
