import type { ReactNode } from 'react'
import { BrandMark } from '@/components/BrandMark'

/** 找不到页面或页面出错时的提示，不依赖任何接口和其他页面的代码。 */
export function Lost({
  title,
  children,
  action,
}: {
  title: string
  children?: ReactNode
  action: ReactNode
}) {
  return (
    <div className="obs-lost">
      <BrandMark size={48} />
      <h1>{title}</h1>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}
