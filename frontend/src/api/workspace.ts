import { getAuthToken } from '@/stores/authStore'
import {useQuery} from '@tanstack/react-query'
export type Library={id:number;name:string;role:string;archived:boolean}
export const currentId=Number(sessionStorage.getItem("kb"))||1
export const roles:Record<string,string>={owner:"所有者",manager:"管理员",editor:"编辑者",reader:"只读"}
export const modes:Record<string,string>={auto:"自动路由",vector:"纯向量",hybrid:"混合检索",graph:"图谱增强",agent:"智能体"}
export function switchLibrary(id:number){
 sessionStorage.setItem("kb",String(id))
 window.location.assign("/")
}
export async function api<T>(path:string,method="GET",body?:unknown):Promise<T>{
 const res=await fetch('/api/'+path,{method,headers:{Authorization:'Bearer '+getAuthToken(),'Content-Type':'application/json','X-KB-ID':String(path.startsWith('libraries')?1:currentId)},body:body?JSON.stringify(body):undefined})
 if(!res.ok)throw new Error((await res.json().catch(()=>null))?.message || '请求失败 '+res.status)
 return res.status===204?undefined as T:res.json()
}
export function useLibraries(){
 const query=useQuery({queryKey:["libraries"],queryFn:()=>api<Library[]>("libraries"),refetchInterval:15000})
 const current=query.data?.find(k=>k.id===currentId&&!k.archived)
 const manages=['owner','manager'].includes(current?.role??'')
 return {query,current,manages,edits:manages||current?.role==='editor'}
}
