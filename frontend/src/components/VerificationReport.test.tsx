import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import VerificationReport from './VerificationReport'

afterEach(cleanup)

it('展示重算算式，每条未通过原因只出现一次', () => {
  render(
    <VerificationReport
      numbers={{ steps: [{ meaning: '作废股数', expression: '1200 * 20%', value: 240 }] }}
      verification={{
        checks: [{ index: 1, supported: false, reason: '数字不符' }],
        missing: ['生效日期'],
        issues: ['数字不符', '生效日期', '资料中没有“苏黎世”'],
      }}
    />,
  )
  expect(screen.getByText('1200 * 20% = 240')).toBeTruthy()
  expect(screen.getAllByText('数字不符')).toHaveLength(1)
  expect(screen.getAllByText(/生效日期/)).toHaveLength(1)
  expect(screen.getByText('资料中没有“苏黎世”')).toBeTruthy()
})

it('旧记录没有新增字段时照常展示', () => {
  render(
    <VerificationReport
      verification={{ checks: [{ index: 1, supported: true, reason: '一致' }], missing: [] }}
    />,
  )
  expect(screen.getByText('一致')).toBeTruthy()
  expect(screen.queryByText('独立重算')).toBeNull()
})
