import { expect, it } from 'vitest'
import { bestSentence, sentences } from './excerpt'

const QUOTE = [
  '托育补贴办法',
  '文档编号：T-01 | 生效日期：2026-03-01',
  '单次费用 | 服务期',
  '1,000 元以下 | 不约定',
  '1,000 元（含）至 5,000 元 | 6 个月',
  '补贴按月发放，离职当月停发。逾期申请不补发。',
].join('\n')

const pick = (claim: string) => {
  const parts = sentences(QUOTE)
  return parts[bestSentence(parts, claim)]?.trim()
}

it('切开后能拼回原文', () => {
  expect(sentences(QUOTE).join('')).toBe(QUOTE)
})

it('表格按数字找到对应的那一行，正文按字面找到那一句', () => {
  expect(pick('费用为 3000 元，属于 1,000 元至 5,000 元区间，服务期 6 个月')).toBe(
    '1,000 元（含）至 5,000 元 | 6 个月',
  )
  expect(pick('《托育补贴办法》规定，离职当月不再发放补贴')).toBe('补贴按月发放，离职当月停发。')
  expect(pick('天气晴朗')).toBeUndefined()
})
