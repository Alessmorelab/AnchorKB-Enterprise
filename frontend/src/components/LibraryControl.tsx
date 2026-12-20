import {useState} from 'react'
import {Button, Drawer, Input, Select, Space, App, Alert, Popconfirm, Tag, Divider} from 'antd'
import {SettingOutlined, DatabaseOutlined} from '@ant-design/icons'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {api,currentId,roles,switchLibrary,useLibraries} from '@/api/workspace'
import {useAuthStore} from '@/stores/authStore'

export function LibraryControl(){
 const {current,manages,query}=useLibraries()
 const admin=useAuthStore(s=>s.user?.isAdmin)
 const [open,toggle]=useState(false)
 const [name,setName]=useState('')
 const [username,setUser]=useState('')
 const [role,setRole]=useState("reader")
 const [alias,setAlias]=useState('')
 const [canonical,setCanonical]=useState('')
 const {message}=App.useApp()
 const qc=useQueryClient()
 const path='libraries/'+currentId+'/members'
 const members=useQuery({queryKey:['members',currentId],queryFn:()=>api<{username:string;role:string;user_id:string}[]>(path),enabled:open&&manages})
 const aliases=useQuery({queryKey:['aliases',currentId],queryFn:()=>api<{alias:string;canonical:string}[]>('ops/aliases'),enabled:open&&manages})
 async function action(path:string,method:string,body?:unknown){
  try{
   const result=await api<{id?:number}>(path,method,body)
   if(result.id){switchLibrary(result.id);return}
   if(path==='libraries/'+currentId){switchLibrary(1);return}
   await qc.invalidateQueries()
   message.success('已更新')
  }catch(e){message.error((e as Error).message)}
 }
 return <Space wrap>
 <DatabaseOutlined/>
 <Select aria-label="切换知识库" value={current?.id} placeholder="选择知识库" style={{width:190}} options={query.data?.filter(k=>!k.archived).map(k=>({value:k.id,label:k.name}))} onChange={switchLibrary}/>
 <Tag>{roles[current?.role??'']}</Tag>
 {(manages||admin)&&<Button type="text" icon={<SettingOutlined/>} onClick={()=>toggle(true)}>管理知识库</Button>}
 <Drawer width={525} title={current?.name+' · 管理'} open={open} onClose={()=>toggle(false)}>
 {admin&&<>
 <h3>创建知识库</h3><Space.Compact style={{width:'100%'}}><Input placeholder="新知识库名称" value={name} onChange={e=>setName(e.target.value)}/><Button type="primary" disabled={!name.trim()} onClick={()=>action('libraries','POST',{name})}>创建并进入</Button></Space.Compact>
 <Divider/></>}
 <h3>成员权限</h3>
 <Alert type="info" showIcon message={currentId===1?'默认库对所有登录用户开放只读访问，仍受文档标签限制。':'新库仅成员及系统管理员可访问，文档标签继续生效。'}/>
 <Space wrap style={{margin:'16px 0'}}><Input placeholder="已注册的用户名" value={username} onChange={e=>setUser(e.target.value)}/><Select value={role} style={{width:98}} options={Object.entries(roles).filter(([r])=>current?.role==='owner'||!['owner','manager'].includes(r)).map(([value,label])=>({value,label}))} onChange={setRole}/>
 <Button disabled={!username} onClick={()=>action(path,"PUT",{username,role})}>授权 / 更新</Button></Space>
 {members.data?.map(m=><div key={m.user_id} className="ops-line"><span>{m.username}</span><Tag>{roles[m.role]}</Tag><Popconfirm title="移除此成员的授权？" onConfirm={()=>action(path+'/'+m.user_id,"DELETE")}><Button type="link" danger>撤销</Button></Popconfirm></div>)}
 <Divider/><h3>实体别名</h3><p>在当前库内合并检索同一实体的不同名称。一个别名只能对应一个标准名。</p>
 <Space.Compact><Input placeholder="别名" value={alias} onChange={e=>setAlias(e.target.value)}/><Input placeholder="标准名" value={canonical} onChange={e=>setCanonical(e.target.value)}/><Button disabled={!alias||!canonical} onClick={()=>action('ops/aliases','PUT',{alias,canonical})}>关联</Button></Space.Compact>
 {aliases.data?.map(a=><div key={a.alias} className="ops-line">{a.alias} → {a.canonical}<Button type="link" onClick={()=>action("ops/aliases?alias="+encodeURIComponent(a.alias),"DELETE")}>移除</Button></div>)}
 {admin&&<><Divider/>{currentId!==1&&<Popconfirm title="移入回收站并暂停所有成员访问？" onConfirm={()=>action("libraries/"+currentId,"DELETE")}><Button danger>删除当前知识库</Button></Popconfirm>}
 {query.data?.some(k=>k.archived)&&<h3>回收站</h3>}{query.data?.filter(k=>k.archived).map(k=><div className="ops-line" key={k.id}>{k.name}<Button onClick={()=>action("libraries/"+k.id+"?restore=true","DELETE")}>恢复</Button></div>)}</>}
 </Drawer>
 </Space>
}

export function Versions({id,version}:{id:string;version:number}){
 const {manages}=useLibraries()
 const qc=useQueryClient()
 const {message}=App.useApp()
 const path='documents/'+id+'/versions'
 const history=useQuery({queryKey:['documents','versions',id,version],queryFn:()=>api<{pending:boolean;items:{version:number;name:string;size:number}[]}>(path),refetchInterval:q=>q.state.data?.pending?1500:false})
 const [open,toggle]=useState(false)
 async function restore(n:number){
 try{await api(path+'/'+n+'/restore','POST');message.success('正在恢复历史文件，当前版本仍可访问');await qc.invalidateQueries({queryKey:['documents']})}
 catch(e){message.error((e as Error).message)}
 }
 return <><Button onClick={()=>toggle(true)}>版本记录 · v{version}</Button>
 <Drawer title="版本记录" open={open} onClose={()=>toggle(false)}>
 <Alert type="info" message={history.data?.pending?'正在准备新版本，当前版本继续提供检索':'恢复会重新建立索引，成功后发布为新版本。'}/>
 <h3>当前版本 v{version}</h3>
 {history.data?.items.slice().reverse().map(v=><div key={v.version} className="ops-line">v{v.version} · {v.name} · {v.size} B
 {manages&&<Popconfirm title="发布此历史文件？" onConfirm={()=>restore(v.version)}><Button disabled={history.data?.pending}>恢复</Button></Popconfirm>}</div>)}
 </Drawer></>
}
