import { useState } from 'react'
import { App, Button, Input, Modal, Radio, Space, Tooltip } from 'antd'
import {
  CheckOutlined,
  CopyOutlined,
  DislikeFilled,
  DislikeOutlined,
  LikeFilled,
  LikeOutlined,
} from '@ant-design/icons'
import { useQueryClient } from '@tanstack/react-query'
import { feedbackKey } from '@/api/queryKeys'
import { submitFeedback } from '@/client/sdk.gen'
import type { FeedbackSubmit } from '@/client/types.gen'
import { FEEDBACK_REASONS } from '@/chat/feedback'
import type { UiMessage } from '@/chat/messages'

type Reason = NonNullable<FeedbackSubmit['reason']>

export function AnswerActions({
  message,
  conversationId,
}: {
  message: UiMessage
  conversationId?: string | null
}) {
  const { message: toast } = App.useApp()
  const queryClient = useQueryClient()
  const [rating, setRating] = useState(message.feedback ?? null)
  const [copied, setCopied] = useState(false)
  const [asking, setAsking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [reason, setReason] = useState<Reason>()
  const [comment, setComment] = useState('')

  async function send(body: FeedbackSubmit) {
    const previous = rating
    setRating(body.rating ?? null)
    setSaving(true)
    try {
      await submitFeedback({
        path: { conversation_id: conversationId!, message_id: message.id },
        body,
      })
      setAsking(false)
      if (body.rating) toast.success('谢谢，已发给管理员')
      void queryClient.invalidateQueries({ queryKey: feedbackKey })
    } catch {
      setRating(previous)
    } finally {
      setSaving(false)
    }
  }

  async function copy() {
    // 引用编号离开这个页面就没有意义，一并去掉
    const text = message.content.replace(/\s?\[\d+\]/g, '')
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // 非 HTTPS 页面没有剪贴板权限
      toast.warning('浏览器不允许自动复制，请选中文字后手动复制')
    }
  }

  return (
    <div className="obs-msg-actions">
      <Tooltip title={copied ? '已复制' : '复制回答'}>
        <Button
          type="text"
          size="small"
          aria-label="复制回答"
          icon={copied ? <CheckOutlined /> : <CopyOutlined />}
          onClick={copy}
        />
      </Tooltip>
      {conversationId && message.saved && (
        <>
          <Tooltip title="有帮助">
            <Button
              type="text"
              size="small"
              aria-label="有帮助"
              aria-pressed={rating === 'up'}
              disabled={saving}
              icon={rating === 'up' ? <LikeFilled /> : <LikeOutlined />}
              onClick={() => send({ rating: rating === 'up' ? null : 'up' })}
            />
          </Tooltip>
          <Tooltip title="没有帮助">
            <Button
              type="text"
              size="small"
              aria-label="没有帮助"
              aria-pressed={rating === 'down'}
              disabled={saving}
              icon={rating === 'down' ? <DislikeFilled /> : <DislikeOutlined />}
              onClick={() => (rating === 'down' ? send({ rating: null }) : setAsking(true))}
            />
          </Tooltip>
        </>
      )}

      <Modal
        title="哪里不对？"
        open={asking}
        okText="提交"
        confirmLoading={saving}
        okButtonProps={{ disabled: !reason }}
        onOk={() => send({ rating: 'down', reason, comment: comment.trim() || undefined })}
        onCancel={() => setAsking(false)}
        width={440}
      >
        <Radio.Group value={reason} onChange={(e) => setReason(e.target.value)}>
          <Space orientation="vertical" size={10} style={{ margin: '8px 0 16px' }}>
            {Object.entries(FEEDBACK_REASONS).map(([value, label]) => (
              <Radio key={value} value={value}>
                {label}
              </Radio>
            ))}
          </Space>
        </Radio.Group>
        <Input.TextArea
          aria-label="补充说明"
          placeholder="正确的内容是什么，或应该参考哪份文档（可选）"
          maxLength={1000}
          autoSize={{ minRows: 3, maxRows: 6 }}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
        <p className="obs-sec-note" style={{ margin: '10px 0 0' }}>
          提交后，管理员可以看到这一条问题和回答，看不到其他对话。
        </p>
      </Modal>
    </div>
  )
}
