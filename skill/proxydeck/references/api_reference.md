# ProxyDeck API 参考

默认基础地址：`http://127.0.0.1:8765/api`。除健康检查和登录外均需会话 Cookie；所有修改请求需要请求头 `X-Requested-With: XMLHttpRequest`。

## 认证与健康

- `POST /auth/login`：JSON `{ "username": "admin", "password": "<安全注入>" }`。
- `POST /auth/logout`：退出当前会话。
- `GET /auth/me`：当前用户。
- `GET /health`：无需认证的健康检查。

## 本机进程与服务

- `GET /processes`：真实监听进程；可选 `query`、`proxyOnly=true`、`unmanagedOnly=true`。
- `GET /services`：托管服务列表。
- `POST /services`：创建配置，不自动启动。
- `POST /services/adopt`：接管现有进程；除 ServiceCreate 字段外需要 `pid` 和 `processCreateTime`。
- `GET /services/{id}`：单个托管服务。
- `PATCH /services/{id}`：修改配置；运行中的进程启动配置受保护，先停止再修改。
- `DELETE /services/{id}`：先停止进程与子进程，再删除配置。
- `POST /services/{id}/start|stop|restart`：生命周期操作。
- `GET /services/{id}/logs?tail=200`：最近日志，tail 1–1000。

接管时后端重新读取真实 exe、cmdline 和 cwd，不信任前端提交的可执行文件与参数。目标已退出、PID 复用、已托管、系统保护或启动信息不足时拒绝操作。

## 订阅

- `GET /subscriptions`、`POST /subscriptions`。
- `PATCH /subscriptions/{id}`、`DELETE /subscriptions/{id}`。
- `POST /subscriptions/{id}/refresh`：立即刷新。

SubscriptionCreate 字段：

```json
{
  "name": "主用订阅",
  "url": "https://provider.example.com/subscribe?token=<安全注入>",
  "outputPath": "main.yaml",
  "intervalSeconds": 3600,
  "autoRefresh": true
}
```

`outputPath` 可只填文件名，使用默认订阅目录；绝对路径必须位于允许的写入根目录。默认禁止私网、环回和链路本地订阅地址。下载最大 5 MB，限制重定向，使用同目录临时文件与原子替换。接口只返回 `maskedUrl`，不返回完整 URL。

## 概览与审计

- `GET /overview`：主机指标、托管统计、本机进程统计和资源历史。
- `GET /events?limit=100`：持久审计事件，limit 1–500。

概览统计字段：

- `total/running/degraded/stopped`：托管服务口径。
- `listeningPorts`：托管服务实际监听端口数。
- `discoveredProcesses/discoveredPorts`：本机真实监听口径。
- `unmanagedProcesses`：全部未托管进程，含系统进程。
- `proxyProcesses/unmanagedProxyProcesses`：常见代理分类口径。
- `adoptableProxyProcesses`：可安全接管的代理数。
- `discoveryError`：发现权限或系统错误；非空时不得把 0 当成真实进程数。

## ServiceCreate 核心字段

`name, description, mode, command, args, workingDir, port, healthCheck, healthTarget, autoRestart, maxRetries, restartBackoffSeconds, subscriptionId, restartOnSubscription, expiresAt, envVars`。

- `mode`：`persistent` 或 `temporary`；临时模式必须有含时区的未来 `expiresAt`。
- `args`：字符串数组，每个元素是一个完整参数。
- `healthCheck`：`none`、`tcp`、`http`。
- `envVars`：只写不读，响应仅返回 `envKeys`。
- 启动不使用 Shell；停止包含子进程树；手动停止不会被自愈拉起。
