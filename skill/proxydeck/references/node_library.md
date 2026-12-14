# 节点订阅库参考

## 结构

ProxyDeck 使用三层结构管理节点能力：

1. **订阅源**：本地 v2rayN SQLite、Clash YAML 或远程订阅 URL。
2. **节点**：刷新订阅后解析出的 VMess / Shadowsocks / VLESS / Trojan 节点；缓存原始配置，但接口只返回脱敏信息。
3. **服务**：从单个节点生成独立 0600 权限 xray 配置，由 ProxyDeck 进程监管器托管。

刷新订阅只更新节点缓存，不启动代理；创建端口只生成独立服务，不修改原订阅或 v2rayN 配置。

## 命令

```bash
python "<SKILL_DIR>/scripts/proxydeck_cli.py" node-sources
printf '%s\n' 'https://provider.example.com/subscribe?token=...' | python "<SKILL_DIR>/scripts/proxydeck_cli.py" node-sub-add --name 主订阅 --kind url --location-stdin
python "<SKILL_DIR>/scripts/proxydeck_cli.py" node-refresh 1
python "<SKILL_DIR>/scripts/proxydeck_cli.py" nodes --download
python "<SKILL_DIR>/scripts/proxydeck_cli.py" node-port 12 --port 10819 --name download-node
python "<SKILL_DIR>/scripts/proxydeck_cli.py" --json nodes --tag 下载
```

`--location-stdin` 从标准输入第一行读取订阅链接，避免 token 出现在命令行参数中。本地配置源可直接传路径。

## 环境变量

- `PROXYDECK_V2RAYN_DB`：v2rayN `guiNDB.db` 路径。
- `PROXYDECK_CLASH_CONFIG`：Clash / Mihomo 配置路径。
- `PROXYDECK_XRAY_PATH`：从节点建服务时使用的 xray 可执行文件。
- `PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS`：仅在可信内网启用私网订阅。

## 安全

- 不回显 UUID、密码、完整订阅 URL；用户必须查看时引导其从本机 0600 配置文件读取。
- 订阅默认限制为 http/https、无用户凭证、最多 5 MB、最多 3 次重定向，并拒绝私网地址。
- 不自动批量刷新所有订阅、不自动批量建端口；目标不明确时先列出候选。
- 节点能否出网必须通过真实请求验证；服务 running 不代表节点可用。
