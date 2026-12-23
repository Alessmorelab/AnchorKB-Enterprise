/** 一页文字，其中一行被荧光笔标出：回答始终能指回原文。与 favicon.svg 相同。 */
export function BrandMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <rect width="24" height="24" rx="5.6" fill="#0071e3" />
      <path d="M6.4 7.4h11.2M6.4 16.6h6.6" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
      <rect x="5" y="9.9" width="14" height="4.2" rx="1.4" fill="#ffd426" />
    </svg>
  )
}
