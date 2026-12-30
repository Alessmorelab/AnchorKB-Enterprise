/** 导航用的一组线性图标。线宽和圆角统一，不与 AntD 图标混排。 */

import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement> & { size?: number }

function Icon({ size = 22, children, ...props }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      {children}
    </svg>
  )
}

export const HomeIcon = (p: IconProps) => (
  <Icon {...p}>
    <circle cx="12" cy="12" r="8.2" />
    <path d="m15.2 8.8-1.9 4.5-4.5 1.9 1.9-4.5z" />
  </Icon>
)

export const ChatIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4.2 11.4c0-3.7 3.4-6.6 7.8-6.6s7.8 2.9 7.8 6.6-3.4 6.6-7.8 6.6c-.9 0-1.8-.1-2.6-.4L5.6 19.4l.9-3.2a6.2 6.2 0 0 1-2.3-4.8z" />
    <path d="M9 10.2h6M9 13.2h3.6" />
  </Icon>
)

export const DocsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M6.5 4h7.3L18 8.2V19a1 1 0 0 1-1 1H6.5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z" />
    <path d="M13.5 4.2V8.5h4.3M8.8 12.5h6.2M8.8 15.8h4" />
  </Icon>
)

export const TopicIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4.5 6.2c2.7-.9 5.2-.6 7.5 1v11.6c-2.3-1.6-4.8-1.9-7.5-1z" />
    <path d="M19.5 6.2c-2.7-.9-5.2-.6-7.5 1v11.6c2.3-1.6 4.8-1.9 7.5-1z" />
  </Icon>
)

export const GraphIcon = (p: IconProps) => (
  <Icon {...p}>
    <circle cx="6.2" cy="7.2" r="2.2" />
    <circle cx="17.8" cy="8.8" r="2.2" />
    <circle cx="10.8" cy="17.4" r="2.2" />
    <path d="m8.4 7.5 7.2 1M7.1 9.2l2.8 6.2M16.4 10.5l-4.2 5.2" />
  </Icon>
)

export const AdminIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4.5 7.5h8.3M17.2 7.5h2.3M4.5 16.5h2.3M11.2 16.5h8.3" />
    <circle cx="15" cy="7.5" r="2.2" />
    <circle cx="9" cy="16.5" r="2.2" />
  </Icon>
)

export const SearchIcon = (p: IconProps) => (
  <Icon {...p}>
    <circle cx="11" cy="11" r="6.2" />
    <path d="m15.7 15.7 3.8 3.8" />
  </Icon>
)

export const SunIcon = (p: IconProps) => (
  <Icon {...p}>
    <circle cx="12" cy="12" r="3.8" />
    <path d="M12 3.5v1.8M12 18.7v1.8M3.5 12h1.8M18.7 12h1.8M6 6l1.3 1.3M16.7 16.7 18 18M18 6l-1.3 1.3M7.3 16.7 6 18" />
  </Icon>
)

export const MoonIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M19.3 14.2A7.8 7.8 0 0 1 9.8 4.7a7.8 7.8 0 1 0 9.5 9.5z" />
  </Icon>
)

export const LogoutIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M10 4.5H6.5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1H10M14.5 8.5 18 12l-3.5 3.5M17.5 12H9.8" />
  </Icon>
)

export const ArrowIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 18.5v-13M6.5 11 12 5.5l5.5 5.5" />
  </Icon>
)

export const ChevronIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m7.5 10 4.5 4.5 4.5-4.5" />
  </Icon>
)

export const PanelIcon = (p: IconProps) => (
  <Icon {...p}>
    <rect x="4.5" y="5" width="15" height="14" rx="2.2" />
    <path d="M9.8 5.2v13.6" />
  </Icon>
)

export const PlusIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 5.5v13M5.5 12h13" />
  </Icon>
)
