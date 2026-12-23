import { Button, Result } from 'antd'
import { useRouteError } from 'react-router-dom'

/** 页面渲染出错，或系统升级后旧页面加载不到新版本的文件。 */
export function ErrorPage() {
  const error = useRouteError()
  const outdated = error instanceof Error && /import|module|chunk/i.test(error.message)
  return (
    <Result
      status="warning"
      title={outdated ? '系统已更新' : '页面出错了'}
      subTitle={outdated ? '刷新后即可使用新版本。' : '刷新后仍然出现，请联系管理员。'}
      extra={
        <Button type="primary" onClick={() => window.location.reload()}>
          刷新页面
        </Button>
      }
    />
  )
}
