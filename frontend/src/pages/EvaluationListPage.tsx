/**
 * 评测 run 列表页：表格 + 新建 Modal + 删除 Popconfirm。
 *
 * running 状态的 run 自动 5s 轮询（在 useEvaluationRuns hook 里）。
 */

import { useState } from 'react'
import { App, Button, Form, Input, Modal, Popconfirm, Select, Table } from 'antd'
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import { Link } from 'react-router-dom'
import {
  useCreateEvaluationRun,
  useDeleteEvaluationRun,
  useEvaluationDatasets,
  useEvaluationRuns,
} from '@/api/evaluation'
import type { EvaluationRunListItem } from '@/client/types.gen'

const STATUS_META: Record<string, { tone: string; label: string }> = {
  running: { tone: 'warn', label: '运行中' },
  completed: { tone: 'ok', label: '已完成' },
  failed: { tone: 'bad', label: '失败' },
}

function pct(v: number | null | undefined) {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(1)}%`
}

export function EvaluationListPage() {
  const [page, setPage] = useState(1)
  const pageSize = 20
  const { data, isLoading } = useEvaluationRuns(page, pageSize)
  const [modalOpen, setModalOpen] = useState(false)

  const columns: ColumnsType<EvaluationRunListItem> = [
    {
      title: '名称',
      dataIndex: 'name',
      render: (text, record) => <Link to={`/evaluation/runs/${record.id}`}>{text}</Link>,
    },
    {
      title: '评测集',
      dataIndex: 'dataset_name',
      width: 120,
      render: (text, r) => (
        <span>
          {text}，{r.dataset_size} 题
        </span>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 120,
      render: (status: string, r) => {
        const meta = STATUS_META[status] ?? { tone: '', label: status }
        return (
          <span className={`obs-status ${meta.tone}`}>
            {meta.label}
            {status === 'running' && ` ${r.progress_completed}/${r.progress_total}`}
          </span>
        )
      },
    },
    { title: '忠于原文', dataIndex: 'faithfulness', width: 110, render: pct },
    { title: '切题程度', dataIndex: 'answer_relevancy', width: 110, render: pct },
    { title: '检索精度', dataIndex: 'context_precision', width: 110, render: pct },
    { title: '检索召回', dataIndex: 'context_recall', width: 110, render: pct },
    { title: '引用命中', dataIndex: 'citation_hit_rate', width: 100, render: pct },
    { title: '拒答正确', dataIndex: 'refusal_accuracy', width: 100, render: pct },
    {
      title: '平均耗时',
      dataIndex: 'avg_latency_ms',
      width: 110,
      render: (v: number | null) => (v === null || v === undefined ? '—' : `${(v / 1000).toFixed(2)}s`),
    },
    {
      title: '首字延迟',
      dataIndex: 'avg_first_token_latency_ms',
      width: 120,
      render: (v: number | null) => (v === null || v === undefined ? '—' : `${(v / 1000).toFixed(2)}s`),
    },
    {
      title: '',
      width: 60,
      render: (_, record) => <DeleteRunButton runId={record.id} runName={record.name} />,
    },
  ]

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>历史评测</h1>
          <span>用标注好的题目检查回答质量，可以逐题标记问题原因。</span>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
          新建评测
        </Button>
      </div>
      <Table
        rowKey="id"
        loading={isLoading}
        columns={columns}
        dataSource={data?.items ?? []}
        pagination={{
          current: page,
          pageSize,
          total: data?.total ?? 0,
          onChange: (p) => setPage(p),
          showSizeChanger: false,
        }}
        scroll={{ x: 1400 }}
      />
      <CreateRunModal open={modalOpen} onClose={() => setModalOpen(false)} />
    </div>
  )
}

function DeleteRunButton({ runId, runName }: { runId: string; runName: string }) {
  const { message } = App.useApp()
  const mutation = useDeleteEvaluationRun()
  return (
    <Popconfirm
      title={`删除评测 “${runName}”？`}
      description="其中的全部题目结果会一并删除"
      okType="danger"
      onConfirm={async () => {
        await mutation.mutateAsync(runId)
        message.success('已删除')
      }}
    >
      <Button type="text" aria-label="删除评测" icon={<DeleteOutlined />} />
    </Popconfirm>
  )
}

function CreateRunModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { message } = App.useApp()
  const datasets = useEvaluationDatasets()
  const mutation = useCreateEvaluationRun()
  const [form] = Form.useForm<{ name: string; dataset_name: string }>()

  return (
    <Modal
      title="新建评测"
      open={open}
      onCancel={onClose}
      destroyOnHidden
      onOk={async () => {
        const values = await form.validateFields()
        await mutation.mutateAsync(values)
        message.success('评测已创建，后台开始执行')
        form.resetFields()
        onClose()
      }}
      confirmLoading={mutation.isPending}
      okText="开始评测"
    >
      <Form form={form} layout="vertical" initialValues={{ name: '', dataset_name: 'seed' }}>
        <Form.Item
          name="name"
          label="评测名称"
          rules={[{ required: true, message: '请输入名称' }, { max: 256 }]}
        >
          <Input placeholder="如：接入 rerank 后" />
        </Form.Item>
        <Form.Item
          name="dataset_name"
          label="评测集"
          rules={[{ required: true, message: '请选择评测集' }]}
        >
          <Select
            loading={datasets.isLoading}
            options={(datasets.data?.items ?? []).map((d) => ({
              value: d.name,
              label: `${d.name}（${d.size} 条）`,
            }))}
            placeholder="选择评测集"
          />
        </Form.Item>
      </Form>
    </Modal>
  )
}
