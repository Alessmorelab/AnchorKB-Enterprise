# Linux 部署检查

1. 创建无交互登录的服务账号和同名用户组 ragkb，代码目录放在 /www/wwwroot/rag-kb，账号仅需读和执行权限。虚拟环境必须能从该账号访问，不要引用开发者家目录中的 Python。
2. 参考根目录 .env.example 设置 .env。只让服务账号和部署管理员读取。使用独立数据库密码、至少 32 字符的随机 JWT_SECRET 和至少 12 位的随机 DEFAULT_ADMIN_PASSWORD。不要复制本机的 .env.accounts、.env.local、.env.cloud 或演示用户数据库。
3. 启动 PostgreSQL 和 Redis Stack。主 Compose 只绑定回环地址。使用 override 时，同步修改应用的数据库、Redis 和 Celery 地址。配置 COS 或将 DISK_STORAGE 设为 true，RAG_STORAGE_DIR 设为 /var/lib/rag-kb。API 和 Worker 必须共享文件目录。备份数据库、文件和加密后的配置，在副本上验证恢复。
4. 使用 Python 3.12。在 backend 下执行 uv sync --frozen 和 .venv/bin/alembic upgrade head，按需运行 .venv/bin/python -m app.ingestion.backfill。部署两个 service 文件，先用 systemd-analyze verify 检查，再启用。日志目录由 systemd 管理。
5. frontend 下执行 npm ci 和 npm run build。按实际域名、日志目录、证书调整 nginx.conf，启用 HTTPS，配置受信任来源。用 nginx -t 验证。不要将模板中的纯 HTTP 站点直接暴露到公网。切换到 HTTPS 之后再启用 HSTS。
6. 在预发布库验证登录、角色、上传、旧版回滚、拒答、SSE 中断和备份恢复。压测脚本默认只访问本机，不要在生产用户会话或无预算限制的云端服务上跑测试。核对监控的采样窗口和异常数，确认没有密钥或未脱敏数据进入日志。
