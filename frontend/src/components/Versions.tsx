import { useState } from 'react'
import { App, Button, Drawer, Popconfirm } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, useLibraries } from '@/api/workspace'
import { formatSize } from '@/utils/format'

interface History {
  pending: boolean
  items: { version: number; name: string; size: number }[]
}

export function Versions({ id, version }: { id: string; version: number }) {
  const { manages } = useLibraries()
  const { message } = App.useApp()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const path = `documents/${id}/versions`
  const history = useQuery({
    queryKey: ['documents', 'versions', id, version],
    queryFn: () => api<History>(path),
    refetchInterval: (q) => (q.state.data?.pending ? 1500 : false),
  })

  async function restore(n: number) {
    try {
      await api(`${path}/${n}/restore`, 'POST')
      message.success('正在恢复，完成前仍使用当前版本')
      await qc.invalidateQueries({ queryKey: ['documents'] })
    } catch (e) {
      message.error((e as Error).message)
    }
  }

  return (
    <>
      <Button onClick={() => setOpen(true)}>历史版本</Button>
      <Drawer title="历史版本" open={open} onClose={() => setOpen(false)}>
        <div className="obs-drawer-groups">
          <div className="obs-group">
            <div className="obs-group-row">
              <div>
                版本 {version}
                <small>{history.data?.pending ? '新版本正在处理' : '当前使用'}</small>
              </div>
            </div>
            {history.data?.items
              .slice()
              .reverse()
              .map((v) => (
                <div key={v.version} className="obs-group-row">
                  <div>
                    版本 {v.version}
                    <small>
                      {v.name}，{formatSize(v.size)}
                    </small>
                  </div>
                  {manages && (
                    <Popconfirm
                      title={`恢复到版本 ${v.version}？`}
                      okText="恢复"
                      onConfirm={() => restore(v.version)}
                    >
                      <Button size="small" disabled={history.data?.pending}>
                        恢复
                      </Button>
                    </Popconfirm>
                  )}
                </div>
              ))}
          </div>
          <p className="obs-group-note">恢复会重新处理旧文件，并作为一个新版本发布。</p>
        </div>
      </Drawer>
    </>
  )
}
