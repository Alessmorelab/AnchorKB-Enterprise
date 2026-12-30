import { useState } from 'react'
import { App, Button, Drawer, Dropdown, Input, Popconfirm, Select, Space } from 'antd'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, currentId, roles, switchLibrary, useLibraries } from '@/api/workspace'
import { ChevronIcon } from '@/components/icons'
import { useAuthStore } from '@/stores/authStore'

/** 当前知识库的名称，点开可切换或管理。 */
export function LibraryControl() {
  const { current, manages, query } = useLibraries()
  const admin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const [open, setOpen] = useState(false)
  const libraries = (query.data ?? []).filter((k) => !k.archived)
  const canManage = manages || admin

  return (
    <>
      <Dropdown
        trigger={['click']}
        menu={{
          selectedKeys: [String(currentId)],
          items: [
            ...libraries.map((k) => ({ key: String(k.id), label: k.name })),
            ...(canManage
              ? [{ type: 'divider' as const }, { key: 'manage', label: '成员、叫法与新建' }]
              : []),
          ],
          onClick: ({ key }) => {
            if (key === 'manage') setOpen(true)
            else if (Number(key) !== currentId) switchLibrary(Number(key))
          },
        }}
      >
        <button type="button" className="obs-library" aria-label={`知识库：${current?.name}，切换`}>
          <span>{current?.name}</span>
          <ChevronIcon size={16} />
        </button>
      </Dropdown>
      <Drawer
        size={520}
        title={`管理“${current?.name ?? ''}”`}
        open={open}
        onClose={() => setOpen(false)}
        destroyOnHidden
      >
        <LibrarySettings admin={admin} manages={manages} />
      </Drawer>
    </>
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
