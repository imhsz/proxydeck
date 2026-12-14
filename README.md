# ProxyDeck

**面向自托管代理的进程与订阅控制中心。**

GitHub：[https://github.com/imhsz/proxydeck](https://github.com/imhsz/proxydeck)

集中管理多个独立启动的常驻代理、临时端口、自动拉取订阅与自愈任务。页面展示的是后端读取的真实进程、端口和主机指标，不内置演示数据，也不依赖云端服务。

## 功能

- **真实进程发现**：读取操作系统监听连接，分开统计本机进程、已托管与未托管，不再把登记数当作本机总数。
- **安全接管现有进程**：按 PID + 创建时间核验身份，读取真实命令与工作目录；接管本身不发送启动或停止信号，系统关键进程禁止接管。
- **CLI 快捷管理**：发现、接管、创建并启动、启停、日志、订阅刷新与 JSON 自动化输出。
- **进程生命周期**：创建、启动、停止、重启、删除；启动不使用 Shell，停止包含子进程树。
- **常驻与临时实例**：常驻服务异常恢复；临时实例到期自动停止。
- **健康与自愈**：进程存活、TCP / HTTP 健康检查，连续失败判定、指数退避与最大重试限制。
- **订阅中心**：定时拉取、5 MB 上限、重定向限制、SSRF 防护、原子写入、SHA-256 变化检测。
- **订阅联动**：内容实际变化时，仅重启已授权联动的运行中服务。
- **可视化**：主机资源曲线、服务健康度、PID、CPU、内存、端口监听状态与最近事件。
- **运行日志**：实时跟随、复制、下载；每个服务最多两个 10 MB 日志文件。
- **安全与审计**：登录限流、HttpOnly 会话、CSRF 请求头、安全响应头、敏感字段脱敏、持久审计。
- **故障恢复**：后端退出不杀被托管进程；重启后通过 PID 与进程创建时间恢复监管，避免 PID 复用误控。

## 技术栈

| 层 | 实现 |
| --- | --- |
| 管理台 | React 19、TypeScript、Vite、TanStack Query、Recharts |
| 管控 API | Python 3.13、FastAPI、psutil、httpx |
| 存储 | SQLite WAL，进程资源曲线保存在内存 |
| 交付 | 单进程静态托管、多阶段 Dockerfile、GitHub Actions CI |

## 快速开始（开发）

要求：Python 3.13+、Node.js 22+。

```bash
# 终端 1：后端，默认 http://127.0.0.1:8765
python -m pip install -r backend/requirements-dev.txt
PYTHONPATH=backend python -m uvicorn app.main:app --reload --port 8765

# 终端 2：前端，默认 http://127.0.0.1:5173
cd frontend
npm ci
npm run dev
```

Windows PowerShell 设置后端模块路径：

```powershell
$env:PYTHONPATH = "backend"
python -m uvicorn app.main:app --reload --port 8765
```

仅开发环境使用初始账号 `admin` / `proxydeck-dev`。生产环境未设置 `PROXYDECK_PASSWORD` 会拒绝启动。

## 生产构建（原生运行）

```bash
cd frontend && npm ci && npm run build && cd ..
python -m pip install -r backend/requirements.lock
export ENV=production
export PROXYDECK_PASSWORD='replace-with-a-long-random-password'
export PROXYDECK_COOKIE_SECURE=false  # 仅本机 HTTP；远程 HTTPS 部署必须改为 true
PYTHONPATH=backend python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

访问 `http://127.0.0.1:8765`。FastAPI 会直接托管 `frontend/dist`。远程访问时，保持后端绑定本机，在前面配置 HTTPS 反向代理，并启用 Secure Cookie。

> 这是高权限管理工具。建议使用专用低权限系统账号运行，仅授予目标代理程序和所需目录的权限，不要以 root / Administrator 常驻。

## Docker Compose

```bash
cp .env.example .env
# 编辑 .env，设置强密码
docker compose up -d --build
```

默认发布到 `127.0.0.1:8765`，数据保存在 `proxydeck-data` 卷。镜像使用非 root 用户、只读根文件系统、移除 Linux capabilities，并提供健康检查。

**容器只能直接管理同一容器命名空间内的进程。** 如果目标是管理宿主机上已经独立运行的 Mihomo、sing-box、Xray 等进程，请使用原生部署，而不是盲目挂载 Docker socket 或开放 host PID。

## macOS 常驻部署

项目提供 `deploy/macos/start_proxydeck.sh` 与 `com.proxydeck.plist`：

1. 将源码放到固定目录，例如 `/Volumes/MAC-DATA/workspace/proxydeck`。
2. 创建 Python 3.11+ 虚拟环境并安装 `backend/requirements.lock`。
3. 创建权限为 `0600` 的 `~/.config/proxydeck/env`，至少包含 `ENV=production`、`PROXYDECK_PASSWORD` 和绑定地址。
4. 安装 plist 到 `~/Library/LaunchAgents/`，使用 `launchctl bootstrap gui/$(id -u) ...` 常驻启动。

macOS 会拒绝 `psutil.net_connections()` 读取部分进程的监听表；后端会自动回退到无 Shell、带超时的 `lsof -F` 只读解析。需要管理本机代理时仍应通过 ProxyDeck 明确接管，不会自动批量接管系统服务。

`scripts/inspect_v2rayn_nodes.py` 与 `scripts/inspect_v2rayn_profile.py` 只读取 v2rayN SQLite 的节点备注、字段结构和安全枚举，不输出地址、UUID 或密钥；`scripts/build_download_proxy_config.py` 可从精确匹配的 VMess 节点备注生成本机 0600 权限的独立 xray 配置。

## 配置服务示例

以 Mihomo 为例，不同平台只需调整真实路径：

| 字段 | 示例 |
| --- | --- |
| 可执行文件 | `/usr/local/bin/mihomo` 或 `C:\Tools\mihomo.exe` |
| 启动参数 | 每行一个：`-f`、`/etc/mihomo/config.yaml` |
| 代理端口 | `7890` |
| 健康检查 | TCP，目标留空则检查 `127.0.0.1:7890` |
| 自愈 | 开启，基础退避 2 秒，最大重试 5 次 |

参数按数组直接交给操作系统，**每行就是一个完整参数**，不经过 Shell 拆分。含空格的路径无需额外添加引号。

订阅输出可以只填 `main.yaml`，文件会写入后端默认订阅目录；代理启动参数引用该真实文件。需要写入其他配置目录时，通过 `PROXYDECK_ALLOWED_WRITE_ROOTS` 显式授权。默认阻止私网订阅源；可信内网源可设置 `PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS=true`。

## CLI 快捷创建与接管

在项目根目录安装一次：

```bash
python -m pip install -e ./backend
```

随后使用 `proxydeck`；如果当前 Python 的 `Scripts` 目录不在 PATH，可等价使用 `python -m proxydeck_cli`，无需修改系统环境变量。首次执行会隐藏提示输入密码，也可通过 `PROXYDECK_PASSWORD` 或全局 `--password-stdin` 安全提供。

```bash
# 查看本机真实监听进程，只看常见代理且未托管的进程
proxydeck discover --proxy --unmanaged

# 接管 discover 返回的实际 PID；只登记，不重启原进程
proxydeck adopt 12345 --name xray-main --auto-restart

# 一条命令创建并启动；每个 --arg 是一个完整参数
proxydeck quick --name mihomo-main \
  --command "C:\\Tools\\mihomo.exe" \
  --arg=-f \
  --arg="C:\\Tools\\mihomo\\config.yaml" \
  --port 7890 --health tcp --start

# 日常管理
proxydeck ps
proxydeck restart 1
# v2rayN 等应用更换代理进程 PID 后，可重绑到现有进程而不启动新实例
proxydeck rebind 2 46752 1797256371.8064835
proxydeck logs 1 --tail 200
proxydeck subscriptions --refresh 1

# 自动化输出；全局选项放在子命令前
proxydeck --json overview
proxydeck --json discover --proxy --unmanaged
```

短横线开头的启动参数使用 `--arg=-f` 形式，避免被 CLI 自身解析。含空格的参数作为同一个引号参数传入。删除服务需要显式追加 `--yes`。远程后端通过全局 `--url https://你的域名` 指定；本机请求默认绕过系统代理，确有代理需求时使用 `--trust-env`。

## 节点订阅库：订阅 → 节点 → 服务

v1.2 新增独立的节点订阅数据链，与管理配置文件的“配置订阅”分开：

- **订阅源**：自动发现本机 v2rayN `guiNDB.db` / Clash `config.yaml`，也支持手动录入订阅 URL 或本地路径。
- **节点库**：刷新后解析 VMess、Shadowsocks、VLESS、Trojan 与 Clash YAML / 分享链接；页面只展示脱敏地址和标签，不回显 UUID、密码或完整订阅 URL。
- **服务**：从单个节点创建独立 HTTP 代理端口，自动生成 `0600` 权限 xray 配置并交给进程监管器托管；可启停、看日志、设置自愈。

```bash
# 自动发现本机配置源
proxydeck node-sources

# 手动录入订阅链接；含 token 的链接建议从标准输入读取
printf '%s\n' 'https://provider.example.com/subscribe?token=...' | proxydeck node-sub-add --name 主订阅 --kind url --location-stdin

# 刷新节点列表并查看节点
proxydeck node-refresh 1
proxydeck nodes --download
proxydeck --json nodes --tag 下载

# 从节点开端口并启动
proxydeck node-port 12 --port 10819 --name download-z05
```

通过环境变量可指定解析与安全边界：

- `PROXYDECK_V2RAYN_DB`：v2rayN 配置库路径
- `PROXYDECK_CLASH_CONFIG`：Clash / Mihomo 配置路径
- `PROXYDECK_XRAY_PATH`：生成节点服务时使用的 xray 可执行文件
- `PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS`：仅在可信内网需要私网订阅链接时启用

默认禁止私网订阅地址、限制订阅大小 5 MB 和最多 3 次重定向。刷新节点只改变节点缓存，不会自动启动或重启代理服务；创建端口必须逐节点显式操作。

新增 API：`GET /api/proxy-sources/detect`、`GET|POST /api/proxy-subscriptions`、`PATCH|DELETE /api/proxy-subscriptions/{id}`、`POST /api/proxy-subscriptions/{id}/refresh`、`GET /api/proxy-nodes`、`POST /api/proxy-nodes/{id}/service`。

## WorkBuddy Skill

项目同时提供用户级 WorkBuddy Skill，让自然语言请求走同一套真实 CLI / API：

- “看看现在有哪些 xray 进程和端口”
- “接管 10808 对应的代理，但不要重启它”
- “用 Mihomo 创建一个常驻服务并查看日志”
- “刷新指定订阅，列出最近的自愈事件”

Skill 源文件位于 `skill/proxydeck/`，包含 `SKILL.md`、独立 CLI、命令参考、API 参考和安全工作流。分发包由 Skill Creator 校验并生成到 `dist/proxydeck.zip`。

安装到其他机器时，将 zip 中的 `proxydeck/` 目录解压到 `~/.workbuddy/skills/`，然后在 WorkBuddy 技能设置中确认启用。当前开发机已安装到 `C:/Users/hsz/.workbuddy/skills/proxydeck/` 并验证可识别。修改 CLI 时同步更新 `backend/proxydeck_cli.py` 与 `skill/proxydeck/scripts/proxydeck_cli.py`，重新打包并安装，避免版本漂移。

Skill 默认只读发现；目标模糊时先询问，不批量接管，不擅自停止、重启或删除真实进程。凭证通过隐藏输入、环境变量或标准输入提供，不写入 Skill 文件。

## 主要环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ENV` | `development` | 非 development 必须配置密码 |
| `PROXYDECK_HOST` / `PORT` | `127.0.0.1` / `8765` | API 监听地址 |
| `PROXYDECK_USERNAME` / `PASSWORD` | `admin` / 仅开发有默认值 | 单操作员凭证 |
| `PROXYDECK_DATA_DIR` | `backend/data` | 数据库、日志、默认订阅目录 |
| `PROXYDECK_FRONTEND_DIR` | `frontend` | 优先加载其中的 `dist`，也可直接指向构建目录 |
| `PROXYDECK_ALLOWED_WRITE_ROOTS` | 空 | 额外订阅写入根目录，使用 OS 路径分隔符 |
| `PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS` | `false` | 是否允许私网 / 环回订阅源 |
| `PROXYDECK_COOKIE_SECURE` | 生产默认 `true` | HTTPS 下必须启用 |
| `PROXYDECK_MONITOR_INTERVAL_SECONDS` | `2` | 进程监控周期 |
| `PROXYDECK_HEALTH_FAILURE_THRESHOLD` | `3` | 连续失败多少次触发自愈 |

完整默认值见 `backend/app/config.py`。开发依赖使用带兼容范围的 `requirements.txt`，生产部署使用已验证且完全锁定版本（含间接依赖）的 `requirements.lock`。

## API

除 `/api/health` 与登录外，接口均需会话 Cookie；修改请求还需 `X-Requested-With: XMLHttpRequest`。

- `POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`
- `GET /api/processes`（支持 `query`、`proxyOnly`、`unmanagedOnly`）
- `GET|POST /api/services`，`POST /api/services/adopt`，`GET|PATCH|DELETE /api/services/{id}`
- `POST /api/services/{id}/start|stop|restart`，`GET /api/services/{id}/logs`
- `GET|POST /api/subscriptions`，`PATCH|DELETE /api/subscriptions/{id}`
- `POST /api/subscriptions/{id}/refresh`
- `GET /api/overview`、`GET /api/events`、`GET /api/health`

开发环境可访问 `/docs` 查看 OpenAPI 文档；生产环境默认关闭交互文档，保留 `/openapi.json` 供受控工具使用。

## 测试

```bash
PYTHONPATH=backend python -m pytest backend/tests -q
cd frontend && npm run lint && npm test && npm run build
docker build -t proxydeck:test .
```

CI 对后端测试、前端 lint / 测试 / 构建以及 Docker 镜像构建分别执行检查。

## 备份与升级

1. 记录当前版本并阅读变更说明。
2. 短暂停止管控后端，完整备份数据目录（数据库、WAL、日志和订阅文件）。
3. 更新代码与锁定依赖，运行测试后再启动。
4. 后端停止不会自动杀掉被托管进程；升级前应明确哪些服务会继续对外提供代理。

当前版本采用单主机、单操作员、单后端实例设计；资源历史在重启后清空。外部进程必须经过明确的“接管”操作才纳入控制，不会自动批量接管。进程启动参数与工作目录会保存在本机数据库用于恢复启动，需按敏感配置保护。多节点、RBAC、外部通知和持久时序指标是后续独立迭代方向，不在页面里提供无效开关。

## 开源

MIT License。参与开发见 [CONTRIBUTING.md](CONTRIBUTING.md)，漏洞报告见 [SECURITY.md](SECURITY.md)。
