import { expect, it } from 'vitest'
import { plainText } from './plainText'

it('来源预览不显示 Markdown 标记，表格仍能看出分栏', () => {
  const quote = [
    '## 二、违纪等级',
    '| 等级 | 处理 |',
    '| --- | :---: |',
    '| **严重** | 解除合同 |',
    '- **记过**：12 个月内不得晋升',
    '文档编号：A-1 | 生效日期：2026-03-01',
  ].join('\n')
  expect(plainText(quote)).toBe(
    [
      '二、违纪等级',
      '等级 | 处理',
      '严重 | 解除合同',
      '- 记过：12 个月内不得晋升',
      '文档编号：A-1 | 生效日期：2026-03-01',
    ].join('\n'),
  )
  expect(plainText('单价 5 * 3，负数 -3')).toBe('单价 5 * 3，负数 -3')
})
