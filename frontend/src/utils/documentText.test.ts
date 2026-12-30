import { expect, it } from 'vitest'
import { groupPieces, joinPieces, parseRows } from './documentText'

it('拼接时去掉相邻片段重复的部分', () => {
  expect(
    joinPieces(['一、缴纳\n\n在系统里申请，由专人办理。', '在系统里申请，由专人办理。\n\n二、证明']),
  ).toBe('一、缴纳\n\n在系统里申请，由专人办理。\n\n二、证明')
})

it('没有重复时按原来的断法接上', () => {
  expect(joinPieces(['第一段', '第二段'])).toBe('第一段\n\n第二段')
  expect(joinPieces(['半句话', '，剩下半句'])).toBe('半句话，剩下半句')
  expect(joinPieces(['| 甲 | 1 |', '| 乙 | 2 |'])).toBe('| 甲 | 1 |\n| 乙 | 2 |')
})

it('同一标题下的片段归在一起，标题不重复出现', () => {
  expect(
    groupPieces([
      { section_path: '设备', content: '设备\n\n名称：甲；数量：1' },
      { section_path: '设备', content: '名称：乙；数量：2' },
      { section_path: '账号', content: '账号\n说明' },
    ]),
  ).toEqual([
    { title: '设备', lines: ['名称：甲；数量：1', '名称：乙；数量：2'] },
    { title: '账号', lines: ['说明'] },
  ])
})

it('还原表格，单元格里自带的分号和冒号不会错位', () => {
  expect(
    parseRows([
      '事项：换电脑；时限：3 天；说明：先备份；旧机须归还',
      '事项：装软件；时限：1 天；说明：注意：只装目录内的',
      '事项：打印机；时限：4 小时',
      '事项：邮箱；时限：1 天；说明：最大 100 GB',
    ]),
  ).toEqual({
    columns: ['事项', '时限', '说明'],
    rows: [
      ['换电脑', '3 天', '先备份；旧机须归还'],
      ['装软件', '1 天', '注意：只装目录内的'],
      ['打印机', '4 小时', ''],
      ['邮箱', '1 天', '最大 100 GB'],
    ],
  })
  expect(parseRows(['普通的一句话', '又一句'])).toBeNull()
})
