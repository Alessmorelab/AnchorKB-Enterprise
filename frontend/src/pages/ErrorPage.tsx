import { Button } from 'antd'
import { useRouteError } from 'react-router-dom'
import { Lost } from '@/components/Lost'

/** 页面渲染出错，或系统升级后旧页面加载不到新版本的文件。 */
export function ErrorPage() {
  const error = useRouteError()
  const outdated = error instanceof Error && /import|module|chunk/i.test(error.message)
  return (
    <Lost
      title={outdated ? '系统已更新' : '页面出错了'}
      action={
        <Button type="primary" onClick={() => window.location.reload()}>
          刷新页面
        </Button>
      }
    >
      {outdated ? '刷新后即可使用新版本。' : '刷新后仍然出现，请联系管理员。'}
    </Lost>
  )
}
