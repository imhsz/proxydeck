---
name: proxydeck
description: 用于通过 ProxyDeck 真实 API 和 CLI 发现、查看、接管、创建、启动、停止、重启、删除本机代理进程，以及管理监听端口、运行日志、订阅和审计。还支持订阅→节点→服务结构：自动发现 v2rayN/Clash 配置、手动录入订阅链接、刷新节点列表、按节点创建受管端口。用户提到 ProxyDeck、xray、v2rayN、mihomo、clash、sing-box、代理端口、节点订阅、节点列表、订阅链接、按节点开端口、常驻或临时进程、进程自愈，或要求快捷创建代理服务时使用。所有状态必须来自真实系统，不用于无关的股票或量化任务。
agent_created: true
---

# ProxyDeck

## 目标

通过真实 ProxyDeck 后端和随附 CLI 管理本机代理基础设施。区分“本机监听进程”“托管服务”“未托管代理”“可接管代理”，不得把 ProxyDeck 登记数当作本机服务总数，不得编造进程、PID、端口、订阅或执行结果。

## 准备

1. 将 `<SKILL_DIR>` 替换为本 SKILL.md 所在目录的绝对路径。
2. 使用随附脚本执行命令：

   ```bash
   python "<SKILL_DIR>/scripts/proxydeck_cli.py" overview
   ```

3. 默认连接 `http://127.0.0.1:8765`。远程或不同端口通过全局 `--url` 或 `PROXYDECK_URL` 指定。
4. 优先从 `PROXYDECK_PASSWORD` 读取凭证；交互环境使用隐藏输入；自动化使用全局 `--password-stdin`。不得在聊天、日志、命令参数或交付文件中回显密码。
5. 本机 HTTP 请求默认绕过系统代理；确需系统代理时添加全局 `--trust-env`。
6. 连接失败时报告真实错误并核对后端是否运行，不得伪造离线数据。需要启动后端时先定位项目，再按 `references/commands.md` 的启动说明执行。

## 任务路由

### 查看概览或本机服务

- 查看主机与统计：执行 `overview`。
- 查看常见代理：执行 `discover --proxy`。
- 查看未托管代理：执行 `discover --proxy --unmanaged`。
- 查看全部监听进程：执行 `discover`，不得省略“其中包含系统进程”的说明。
- 查看已托管服务：执行 `ps`。
- 自动化解析时在全局位置添加 `--json`，例如 `python "<SKILL_DIR>/scripts/proxydeck_cli.py" --json discover --proxy`。
- 默认用表格返回 PID、进程、真实端口、托管状态和可接管状态，并注明数量为动态快照。

### 节点订阅库：订阅 → 节点 → 服务

- 发现本机配置源：执行 `node-sources`，只添加用户确认的来源，不自动接管。
- 录入订阅：执行 `node-sub-add --name <名称> --kind url --location-stdin`，从标准输入读取链接；本地配置使用 `local_v2rayn` 或 `local_clash`。
- 刷新节点：执行 `node-refresh <订阅ID>`，只刷新节点缓存，不启动任何代理。
- 查看节点：执行 `nodes`，使用 `--download`、`--tag`、`--subscription-id` 筛选；自动化解析添加全局 `--json`。
- 从节点开端口：用户明确指定节点 ID、监听端口后执行 `node-port <节点ID> --port <端口> --name <名称>`；不要批量建端口。
- 节点接口只提供脱敏地址、协议和标签。不得回显 UUID、密码或完整订阅链接。
- 刷新节点不会启动代理；创建端口不会修改原节点配置。节点不可用时如实报告，不猜测替代节点。

### 接管现有代理

1. 先执行 `discover --proxy --unmanaged`，按用户给出的名称、PID 或端口定位。
2. 仅使用返回 `adoptable=true` 的进程；不可接管时返回真实 `reason`，不得绕过。
3. 目标不唯一时列出候选并询问，不得猜测 PID。
4. 用户已明确指定目标时执行 `adopt <PID> --name <名称> --auto-restart`；模糊请求先确认。
5. 接管只登记并监控，不启动、停止或重启原进程。结果必须核对返回 PID 与目标一致。
6. 不批量接管，不接管系统关键进程或 ProxyDeck 自身。

### 快捷创建服务

1. 收集真实可执行文件、完整启动参数、名称、端口、常驻或临时模式、健康检查和自愈策略。
2. 缺少命令或目标不明确时先询问，不得填入假路径或假命令。
3. 使用 `quick` 或 `create`，需要立即运行时添加 `--start`。
4. 每个 `--arg` 只传一个完整参数；短横线开头的参数使用 `--arg=-f`，含空格路径使用 Shell 引号包围。
5. 临时实例必须提供含时区的未来 `--expires`。
6. 创建后返回真实服务 ID、状态与 PID；启动失败时保留真实错误并建议读取日志。

### 启停、日志与删除

- 先通过 `ps` 核对服务 ID 和名称。
- 用户明确指定动作和目标时执行对应 `start`、`stop`、`restart`；模糊或多个候选先确认。
- 查看日志执行 `logs <ID> --tail <行数>`，如实转述错误，不补写日志内容。
- 删除属于破坏性操作：明确显示服务 ID、名称和“先停止进程再删除配置”，取得确认后执行 `delete <ID> --yes`。
- 不因后端重启而声称托管进程已停止；后端会按 PID 与创建时间恢复监管。

### 订阅与审计

- 查看订阅执行 `subscriptions`。
- 用户明确指定订阅 ID 时执行 `subscriptions --refresh <ID>`。
- 新建或修改订阅配置前读取 `references/api_reference.md`，通过真实 API 完成，并遵守输出目录和私网访问限制。
- 查看审计执行 `events --limit <数量>`。
- 订阅内容变化只重启已授权联动的服务，不得声称每次刷新都会重启。

## 安全约束

- 执行任何修改操作前读取 `references/safety.md`。
- 不执行用户未授权的停止、重启、删除、批量接管或任意命令。
- 不通过绕过系统保护、权限校验、SSRF 防护或路径限制来完成任务。
- 不把其他进程（System、sshd、数据库、WorkBuddy 等）误认为代理。
- 不把“创建成功”写成“启动成功”，不把“接管成功”写成“重启成功”。
- 命令失败时保留错误码和真实 detail，排查后再决定下一步，不盲目重试破坏性动作。

## 输出格式

优先使用简洁表格：

| 服务/进程 | PID | 端口 | 托管状态 | 运行状态 | 说明 |
| --- | ---: | --- | --- | --- | --- |

执行修改操作后追加：真实服务 ID、原 PID 是否保持、是否需要后续配置，以及验证命令。没有匹配记录时明确写“没有匹配记录”，不得生成示例进程填充页面。

## 资源

- `scripts/proxydeck_cli.py`：独立真实 CLI，所有发现与管理操作的唯一执行入口。
- `references/commands.md`：完整命令、启动方式、参数边界和故障排查。
- `references/api_reference.md`：API、认证和订阅写入参考。
- `references/safety.md`：接管、启停、删除和凭证安全边界。
- `references/node_library.md`：订阅源、节点筛选、建端口和安全边界。
