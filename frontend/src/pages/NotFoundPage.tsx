import { Button } from 'antd'
import { Link } from 'react-router-dom'
import { Lost } from '@/components/Lost'

export function NotFoundPage() {
  return (
    <Lost
      title="没有这个页面"
      action={
        <Link to="/">
          <Button type="primary">回到首页</Button>
        </Link>
      }
    >
      链接可能写错了，或者内容已被删除。
    </Lost>
  )
}
