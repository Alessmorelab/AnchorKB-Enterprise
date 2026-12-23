import { theme, type ThemeConfig } from 'antd'

/** 与 observatory.css 的变量保持一致。AntD 需要具体色值来推导悬停、禁用等状态。 */
const light = {
  page: '#f5f5f7',
  surface: '#ffffff',
  fill: '#e8e8ed',
  fillHover: '#dedee3',
  subtle: '#f5f5f7',
  border: '#d9d9de',
  line: '#ececf0',
  text: '#1d1d1f',
  muted: '#6e6e73',
  accent: '#0071e3',
  link: '#0066cc',
  ok: '#1f7a35',
  warn: '#a05a00',
  bad: '#d70015',
}

const dark: typeof light = {
  page: '#000000',
  surface: '#1c1c1e',
  fill: '#2c2c2e',
  fillHover: '#3a3a3c',
  subtle: '#2c2c2e',
  border: '#3d3d41',
  line: '#2f2f32',
  text: '#f5f5f7',
  muted: '#a1a1a6',
  accent: '#0071e3',
  link: '#2997ff',
  ok: '#30d158',
  warn: '#ff9f0a',
  bad: '#ff6961',
}

export function appTheme(isDark: boolean): ThemeConfig {
  const c = isDark ? dark : light
  return {
    algorithm: isDark ? theme.darkAlgorithm : theme.defaultAlgorithm,
    token: {
      colorPrimary: c.accent,
      colorInfo: c.accent,
      colorLink: c.link,
      colorSuccess: c.ok,
      colorWarning: c.warn,
      colorError: c.bad,
      colorText: c.text,
      colorTextDescription: c.muted,
      colorTextSecondary: c.muted,
      colorTextPlaceholder: isDark ? '#7c7c80' : '#86868b',
      colorBgBase: c.surface,
      colorBgContainer: c.surface,
      colorBgElevated: isDark ? '#252527' : '#ffffff',
      colorBgLayout: c.page,
      colorBorder: c.border,
      colorBorderSecondary: c.line,
      colorSplit: c.line,
      controlHeight: 36,
      controlHeightLG: 48,
      controlHeightSM: 28,
      borderRadius: 10,
      borderRadiusLG: 14,
      borderRadiusSM: 8,
      fontSize: 14,
      fontFamily:
        '-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Segoe UI", "HarmonyOS Sans SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif',
      boxShadowSecondary: isDark
        ? '0 0 0 1px rgba(255,255,255,.08), 0 18px 50px rgba(0,0,0,.6)'
        : '0 0 0 1px rgba(0,0,0,.04), 0 18px 50px rgba(0,0,0,.14)',
      wireframe: false,
    },
    components: {
      Button: {
        primaryShadow: 'none',
        defaultShadow: 'none',
        dangerShadow: 'none',
        borderRadius: 980,
        borderRadiusLG: 980,
        borderRadiusSM: 980,
        paddingInline: 17,
        paddingInlineSM: 11,
        // 次要按钮用灰色填充，不描边
        defaultBg: c.fill,
        defaultBorderColor: 'transparent',
        defaultColor: c.text,
        defaultHoverBg: c.fillHover,
        defaultHoverBorderColor: 'transparent',
        defaultHoverColor: c.text,
        defaultActiveBg: c.fillHover,
        defaultActiveBorderColor: 'transparent',
        defaultActiveColor: c.text,
      },
      Table: {
        headerBg: 'transparent',
        headerColor: c.muted,
        headerSplitColor: 'transparent',
        rowHoverBg: c.subtle,
        borderColor: c.line,
        cellPaddingBlock: 14,
        cellPaddingInline: 14,
      },
      Tag: { defaultBg: c.fill, defaultColor: c.text },
      Segmented: {
        trackBg: c.fill,
        itemSelectedBg: isDark ? '#636366' : '#ffffff',
        itemSelectedColor: c.text,
        borderRadius: 980,
        borderRadiusSM: 980,
        borderRadiusLG: 980,
      },
      Modal: { borderRadiusLG: 20, titleFontSize: 19 },
      Collapse: { headerBg: 'transparent' },
    },
  }
}
