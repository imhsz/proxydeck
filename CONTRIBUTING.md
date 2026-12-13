# 参与 ProxyDeck

感谢让代理基础设施管理变得更可靠。

## 开发流程

1. Fork 仓库并创建语义明确的分支。
2. 安装 Python 3.13+ 与 Node.js 22+。
3. 按 README 启动前后端开发服务。
4. 提交前运行完整检查：

```bash
PYTHONPATH=backend python -m pytest backend/tests -q
cd frontend && npm ci && npm run lint && npm test && npm run build
```

5. 提交 Pull Request，说明行为变化、测试结果与潜在影响。

## 工程约定

- 进程启停、订阅刷新等核心行为必须有自动化测试；修复缺陷时先添加能复现问题的测试。
- 不使用 `shell=True`，不把用户输入拼成 Shell 命令。
- 不在日志、事件、API 响应或截图中提交完整订阅 URL、环境变量值、Cookie 或密码。
- 页面不得用静态演示数据冒充真实运行状态。空、加载、失败状态与正常状态同等重要。
- 数据库结构变化必须提供向后兼容迁移，不能只修改建表语句。
- UI 文案默认使用简体中文，代码标识符与提交信息使用清晰英文。
- 依赖升级应保持锁文件同步，并检查许可证与供应链风险。

## 安全变更

认证、SSRF 防护、路径校验、进程信号处理属于安全敏感区域。此类 PR 需要额外说明威胁模型和回归测试。未公开漏洞请按 `SECURITY.md` 私下报告。
