# ProxyDeck 命令参考

## 随附 CLI

将 `<SKILL_DIR>` 替换为 Skill 安装目录：

```bash
python "<SKILL_DIR>/scripts/proxydeck_cli.py" <全局参数> <子命令> <命令参数>
```

全局 `--json` 必须放在子命令之前。默认后端为 `http://127.0.0.1:8765`，可通过 `--url` 或 `PROXYDECK_URL` 修改。

## 只读命令

```bash
# 主机、本机监听进程、代理与托管统计
python "<SKILL_DIR>/scripts/proxydeck_cli.py" overview

# 全部真实监听进程
python "<SKILL_DIR>/scripts/proxydeck_cli.py" discover

# 仅常见代理、仅未托管、按 PID/端口/名称筛选
python "<SKILL_DIR>/scripts/proxydeck_cli.py" discover --proxy --unmanaged
python "<SKILL_DIR>/scripts/proxydeck_cli.py" discover --query 10808

# 托管服务、日志、订阅、审计
python "<SKILL_DIR>/scripts/proxydeck_cli.py" ps
python "<SKILL_DIR>/scripts/proxydeck_cli.py" logs 1 --tail 200
python "<SKILL_DIR>/scripts/proxydeck_cli.py" subscriptions
python "<SKILL_DIR>/scripts/proxydeck_cli.py" events --limit 30

# JSON 自动化
python "<SKILL_DIR>/scripts/proxydeck_cli.py" --json overview
python "<SKILL_DIR>/scripts/proxydeck_cli.py" --json discover --proxy --unmanaged
```

## 接管与快捷创建

```bash
# 接管真实 PID，不重启原进程
python "<SKILL_DIR>/scripts/proxydeck_cli.py" adopt 12345 --name xray-main --auto-restart

# 创建并启动 Windows 代理
python "<SKILL_DIR>/scripts/proxydeck_cli.py" quick \
  --name mihomo-main \
  --command "C:\\Tools\\mihomo.exe" \
  --arg=-f \
  --arg="C:\\Tools\\mihomo\\config.yaml" \
  --port 7890 --health tcp --start

# Linux / macOS 示例
python "<SKILL_DIR>/scripts/proxydeck_cli.py" quick \
  --name mihomo-main \
  --command /usr/local/bin/mihomo \
  --arg=-f \
  --arg=/etc/mihomo/config.yaml \
  --port 7890 --health tcp --start

# 创建临时实例，到期时间必须含时区且晚于当前时间
python "<SKILL_DIR>/scripts/proxydeck_cli.py" quick \
  --name temp-xray --command /usr/local/bin/xray \
  --arg=run --arg=-c --arg=/etc/xray/config.json \
  --mode temporary --expires 2026-12-14T08:00:00+08:00 --start
```

每个 `--arg` 对应一个操作系统参数，不经过 Shell 拼接。以短横线开头的值使用 `--arg=-f`，不要写 `--arg -f`。

## 修改与删除

```bash
python "<SKILL_DIR>/scripts/proxydeck_cli.py" start 1
python "<SKILL_DIR>/scripts/proxydeck_cli.py" stop 1
python "<SKILL_DIR>/scripts/proxydeck_cli.py" restart 1
# 外部应用更换代理进程 PID 后，重绑到现有进程，避免端口冲突
python "<SKILL_DIR>/scripts/proxydeck_cli.py" rebind 2 46752 1797256371.8064835
python "<SKILL_DIR>/scripts/proxydeck_cli.py" subscriptions --refresh 1
python "<SKILL_DIR>/scripts/proxydeck_cli.py" delete 1 --yes
```

删除前先核对 ID 和名称，并取得明确确认。

## 凭证与代理

- 交互：不传凭证参数，CLI 会隐藏提示输入。
- 环境变量：`PROXYDECK_PASSWORD`，同时支持 `PROXYDECK_USERNAME`。
- 标准输入：在子命令前添加 `--password-stdin`，第一行读取密码。
- 本机默认 `trust_env=false`，避免系统 HTTP 代理把 127.0.0.1 请求转成 absolute-form 导致 404。
- 确需系统代理时添加 `--trust-env`。

## 项目后端启动

完整项目使用 Python 3.13+：

```bash
python -m pip install -r backend/requirements.lock
cd frontend && npm ci && npm run build && cd ..
PYTHONPATH=backend ENV=production PROXYDECK_PASSWORD='<从安全环境注入>' \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Windows PowerShell 设置模块路径：`$env:PYTHONPATH = "backend"`。生产环境未设置密码会拒绝启动。开发默认账号仅用于本机开发，不应用于生产。

## 常见错误

- `401`：凭证或会话错误，重新提供正确凭证。
- `404` 且请求日志出现绝对 URL：本机系统代理干扰，去掉 `--trust-env`。
- `409 PID 已复用`：重新 discover，不使用旧快照。
- `409 端口已占用`：核对真实监听进程，选择其他端口或先明确处理冲突进程。
- `不可接管`：返回真实 reason；启动信息不足、系统保护或已托管时不得强行绕过。
- CLI 命令未找到：使用随附脚本绝对路径，或完整项目的 `python -m proxydeck_cli`。
