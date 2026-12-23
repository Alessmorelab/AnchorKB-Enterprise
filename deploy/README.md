# 部署说明

## 容器部署

1. 参考根目录 .env.example 创建 .env，设置 JWT_SECRET（至少 32 字符）、DEFAULT_ADMIN_PASSWORD（至少 12 位）、POSTGRES_PASSWORD 和模型密钥。数据库密码会拼入连接地址，请只使用字母和数字，例如 `openssl rand -hex 24`。
2. 在仓库根目录执行 `docker compose -f docker-compose.yml -f compose.app.yml up -d --build`。migrate 容器先完成数据库迁移，API 和 Worker 随后启动。更新版本时重复执行即可。
3. 前端与接口默认只监听 127.0.0.1:8080，可用 WEB_BIND、WEB_PORT 调整。容器内是纯 HTTP，对外开放时在前面放置终止 HTTPS 的代理，关闭该代理对 /api/ 的响应缓冲，并设置：
   - TRUSTED_PROXY：容器看到的代理地址，代理在宿主机时通常是 Docker 网桥网关。不设置则所有用户会被登录限流视为同一来源。
   - MCP_ALLOWED_HOSTS：对外域名。不设置则外部访问 /mcp 会返回 421。
   - CORS_ORIGINS：仅当前端与接口不同源时需要。
4. 上传文件保存在 rag_kb_files 卷，由 API 与 Worker 共享。改用腾讯云 COS 时填写 COS 配置并设置 COMPOSE_DISK_STORAGE=false。

## 上线前核对

- 用种子管理员登录后立即在“账号”页修改密码。种子管理员不会被强制改密，由管理员创建的用户会。
- 打开“系统状态”页，确认各项正常。处理建议会直接写在异常项下面。
- 按预算设置 DAILY_QUESTION_LIMIT（每人每天提问上限，0 为不限）。模型没有内置单价时，填写 INPUT_CNY_PER_MILLION 与 OUTPUT_CNY_PER_MILLION，用量页才能估算费用。
- 按公司制度设置 CONVERSATION_RETENTION_DAYS、TRACE_RETENTION_DAYS、AUDIT_RETENTION_DAYS。默认 0 为永久保留，超期记录删除后只能从备份找回。
- 配置定时备份，并在另一台机器上演练一次恢复。

## 备份与恢复

适用于容器部署。每份备份包含数据库、上传文件和校验值，权限为仅本人可读。

```bash
deploy/backup.sh
```

默认写入 ./backups 并保留最近 14 份，用第一个参数换目录，用 KEEP 换份数。每天凌晨两点执行：

```
0 2 * * * cd /path/to/repo && deploy/backup.sh >> backup.log 2>&1
```

备份与应用在同一块磁盘上时，磁盘损坏会一起丢失，请再同步到其他机器。备份不包含 .env，请另行加密保存。使用腾讯云 COS 时备份只含数据库，文件请在 COS 开启版本控制。

恢复会覆盖当前全部数据，脚本先核对校验值，再要求输入确认：

```bash
deploy/restore.sh backups/ragkb-20260101-020000
```

## 监控

- /api/health/ready 供负载均衡与存活探测使用。
- /metrics 输出 Prometheus 指标，前缀 ragkb_，包括请求数与耗时、提问数与耗时、Token 用量。Nginx 不转发该路径，请让 Prometheus 从内网访问 API 的 8100 端口。指标按进程统计，运行多个 API 实例时分别采集。
- LOG_FORMAT=json 输出结构化日志。每个响应带 X-Request-ID，用户报错时可据此在日志与操作日志中查找。

## 外部工具接入（MCP）

用户在“账号”页创建 API 密钥，页面会给出可直接粘贴的配置。端点为 https://域名/mcp/，请求头携带 Authorization: Bearer 密钥，多个知识库时用 X-KB-ID 指定编号。对外提供前须设置 MCP_ALLOWED_HOSTS。人员离职时停用账号，其密钥随之失效。

## systemd 部署

1. 创建无交互登录的服务账号和同名用户组 ragkb，代码目录放在 /www/wwwroot/rag-kb，账号仅需读和执行权限。虚拟环境必须能从该账号访问，不要引用开发者家目录中的 Python。
2. 参考根目录 .env.example 设置 .env。只让服务账号和部署管理员读取。使用独立数据库密码、至少 32 字符的随机 JWT_SECRET 和至少 12 位的随机 DEFAULT_ADMIN_PASSWORD。不要复制本机的 .env.accounts、.env.local、.env.cloud 或演示用户数据库。
3. 启动 PostgreSQL 和 Redis Stack。主 Compose 只绑定回环地址。使用 override 时，同步修改应用的数据库、Redis 和 Celery 地址。配置 COS 或将 DISK_STORAGE 设为 true，RAG_STORAGE_DIR 设为 /var/lib/rag-kb。API 和 Worker 必须共享文件目录。备份数据库、文件和加密后的配置，在副本上验证恢复。
4. 使用 Python 3.12。在 backend 下执行 uv sync --frozen 和 .venv/bin/alembic upgrade head，按需运行 .venv/bin/python -m app.ingestion.backfill。部署两个 service 文件，先用 systemd-analyze verify 检查，再启用。日志目录由 systemd 管理。
5. frontend 下执行 npm ci 和 npm run build。按实际域名、日志目录、证书调整 nginx.conf，把对外域名写入 .env 的 MCP_ALLOWED_HOSTS，启用 HTTPS，配置受信任来源。用 nginx -t 验证。日志写在 /var/log/rag-kb，请用 logrotate（copytruncate）轮转。不要将模板中的纯 HTTP 站点直接暴露到公网。切换到 HTTPS 之后再启用 HSTS。
6. 在预发布库验证登录、角色、上传、旧版回滚、拒答、SSE 中断和备份恢复。压测脚本默认只访问本机，不要在生产用户会话或无预算限制的云端服务上跑测试。核对监控的采样窗口和异常数，确认没有密钥或未脱敏数据进入日志。
