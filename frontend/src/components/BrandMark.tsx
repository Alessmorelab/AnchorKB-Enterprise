/** 锚：顶端的圆环是一处引用，向下落在原文上。与 favicon.svg 相同。 */
export function BrandMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#0a1f2c" />
      <path
        d="M16 11.6V24M7.6 17.4c.5 4.2 3.9 6.7 8.4 6.7s7.9-2.5 8.4-6.7M12.6 14.9h6.8"
        fill="none"
        stroke="#fff"
        strokeWidth="2.3"
        strokeLinecap="round"
      />
      <circle cx="16" cy="8.9" r="2.7" fill="none" stroke="#ff6bb8" strokeWidth="2.3" />
    </svg>
  )
}
