import { useState } from 'react'
import { App, Button, Drawer, Input, Popconfirm, Select, Space, Tooltip } from 'antd'
import { SettingOutlined } from '@ant-design/icons'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, currentId, roles, switchLibrary, useLibraries } from '@/api/workspace'
import { useAuthStore } from '@/stores/authStore'

export function LibraryControl() {
  const { current, manages, query } = useLibraries()
  const admin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const [open, setOpen] = useState(false)

  return (
    <div className="obs-library">
      <div className="obs-library-row">
        <Select
          aria-label="切换知识库"
          variant="filled"
          value={current?.id}
          placeholder="选择知识库"
          options={query.data
            ?.filter((k) => !k.archived)
            .map((k) => ({ value: k.id, label: k.name }))}
          onChange={switchLibrary}
        />
        {(manages || admin) && (
          <Tooltip title="管理知识库">
            <Button
              type="text"
              aria-label="管理知识库"
              icon={<SettingOutlined />}
              onClick={() => setOpen(true)}
            />
          </Tooltip>
        )}
      </div>
      <Drawer
        size={520}
        title={`管理“${current?.name ?? ''}”`}
        open={open}
        onClose={() => setOpen(false)}
        destroyOnHidden
      >
        <LibrarySettings admin={admin} manages={manages} />
      </Drawer>
    </div>
  )
}

function LibrarySettings({ admin, manages }: { admin: boolean; manages: boolean }) {
  const { message } = App.useApp()
  const qc = useQueryClient()
  const { current, query } = useLibraries()
  const [username, setUsername] = useState('')
  const [role, setRole] = useState('reader')
  const [alias, setAlias] = useState('')
  const [canonical, setCanonical] = useState('')
  const [name, setName] = useState('')

  const membersPath = `libraries/${currentId}/members`
  const members = useQuery({
    queryKey: ['members', currentId],
    queryFn: () => api<{ username: string; role: string; user_id: string }[]>(membersPath),
    enabled: manages,
  })
  const aliases = useQuery({
    queryKey: ['aliases', currentId],
    queryFn: () => api<{ alias: string; canonical: string }[]>('ops/aliases'),
    enabled: manages,
  })
  const archived = query.data?.filter((k) => k.archived) ?? []

  async function run(path: string, method: string, body?: unknown) {
    try {
      const result = await api<{ id?: number }>(path, method, body)
      if (path === 'libraries' && result.id) return switchLibrary(result.id)
      if (path === `libraries/${currentId}`) return switchLibrary(1)
      await qc.invalidateQueries()
      message.success('已更新')
      return true
    } catch (e) {
      message.error((e as Error).message)
    }
  }

  return (
    <div className="obs-drawer-groups">
      {manages && (
        <>
          <div className="obs-group-title">成员</div>
          <div className="obs-group">
            {members.data?.map((m) => (
              <div key={m.user_id} className="obs-group-row">
                <div>{m.username}</div>
                <Space>
                  <span className="obs-sec-note">{roles[m.role]}</span>
                  <Popconfirm
                    title={`移除 ${m.username}？`}
                    okText="移除"
                    onConfirm={() => run(`${membersPath}/${m.user_id}`, 'DELETE')}
                  >
                    <Button type="text" size="small" danger>
                      移除
                    </Button>
                  </Popconfirm>
                </Space>
              </div>
            ))}
            <div className="obs-group-row" style={{ flexWrap: 'nowrap' }}>
              <Input
                variant="filled"
                placeholder="已有账号的用户名"
                aria-label="用户名"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
              <Select
                variant="filled"
                aria-label="权限"
                value={role}
                style={{ width: 100, flexShrink: 0 }}
                options={Object.entries(roles)
                  .filter(([r]) => current?.role === 'owner' || !['owner', 'manager'].includes(r))
                  .map(([value, label]) => ({ value, label }))}
                onChange={setRole}
              />
              <Button
                type="primary"
                disabled={!username.trim()}
                onClick={async () => {
                  if (await run(membersPath, 'PUT', { username: username.trim(), role }))
                    setUsername('')
                }}
              >
                添加
              </Button>
            </div>
          </div>
          <p className="obs-group-note">
            {currentId === 1
              ? '默认库的文档所有人都能看，这里只需添加要编辑的人。'
              : '只有成员和系统管理员能访问这个库。'}
            文档上设置的可见标签仍然有效。再次添加同一个人会更新权限。
          </p>

          <div className="obs-group-title">同一事物的不同叫法</div>
          <div className="obs-group">
            {aliases.data?.map((a) => (
              <div key={a.alias} className="obs-group-row">
                <div>
                  {a.alias} 也就是 {a.canonical}
                </div>
                <Button
                  type="text"
                  size="small"
                  danger
                  onClick={() => run(`ops/aliases?alias=${encodeURIComponent(a.alias)}`, 'DELETE')}
                >
                  移除
                </Button>
              </div>
            ))}
            <div className="obs-group-row" style={{ flexWrap: 'nowrap' }}>
              <Input
                variant="filled"
                placeholder="别名，如“人事”"
                aria-label="别名"
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
              />
              <Input
                variant="filled"
                placeholder="标准名，如“人力部”"
                aria-label="标准名"
                value={canonical}
                onChange={(e) => setCanonical(e.target.value)}
              />
              <Button
                type="primary"
                disabled={!alias.trim() || !canonical.trim()}
                onClick={async () => {
                  const body = { alias: alias.trim(), canonical: canonical.trim() }
                  if (await run('ops/aliases', 'PUT', body)) {
                    setAlias('')
                    setCanonical('')
                  }
                }}
              >
                添加
              </Button>
            </div>
          </div>
          <p className="obs-group-note">检索其中一个名称时，会同时找到另一个。</p>
        </>
      )}

      {admin && (
        <>
          <div className="obs-group-title">所有知识库</div>
          <div className="obs-group">
            <div className="obs-group-row" style={{ flexWrap: 'nowrap' }}>
              <Input
                variant="filled"
                placeholder="新知识库的名称"
                aria-label="新知识库的名称"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <Button
                type="primary"
                disabled={!name.trim()}
                onClick={() => run('libraries', 'POST', { name: name.trim() })}
              >
                新建并进入
              </Button>
            </div>
            {archived.map((k) => (
              <div key={k.id} className="obs-group-row">
                <div>
                  {k.name}
                  <small>已归档，成员无法访问</small>
                </div>
                <Button
                  size="small"
                  onClick={() => run(`libraries/${k.id}?restore=true`, 'DELETE')}
                >
                  恢复
                </Button>
              </div>
            ))}
            {currentId !== 1 && (
              <div className="obs-group-row">
                <Popconfirm
                  title="归档这个知识库？"
                  description="所有成员将无法访问。内容会保留，管理员可以随时恢复。"
                  okText="归档"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => run(`libraries/${currentId}`, 'DELETE')}
                >
                  <Button type="link" danger style={{ padding: 0 }}>
                    归档“{current?.name}”
                  </Button>
                </Popconfirm>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
