import type { FeedbackSubmit } from '@/client/types.gen'

export const FEEDBACK_REASONS: Record<NonNullable<FeedbackSubmit['reason']>, string> = {
  wrong: '内容有误',
  incomplete: '回答不完整',
  source: '引用的出处不对',
  refused: '文档里有答案，却说找不到',
  other: '其他',
}
