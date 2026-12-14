import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, Database, FileKey2, Github, HardDrive, KeyRound, LockKeyhole, LogOut, Network, Server, ShieldCheck, TimerReset } from 'lucide-react';
import { api } from '../lib/api';
import { formatBytes, formatDuration } from '../lib/format';
import type { Overview } from '../lib/types';
import { useAuth } from '../components/AuthContext';
import { Button, LoadingBlock, PageHeader } from '../components/ui';
import { ErrorState } from '../components/ErrorState';

export function SettingsPage() {
  const { username, logout } = useAuth();
  const navigate = useNavigate();
  const { data, isLoading, isError, error, refetch } = useQuery({ queryKey: ['overview'], queryFn: () => api<Overview>('/overview') });
  const doLogout = async () => { await logout(); navigate('/login', { replace: true }); };
  return <>
    <PageHeader eyebrow="SYSTEM & SECURITY" title="系统设置" description="查看当前节点、安全边界与存储机制。配置由后端环境变量统一管理。" />
    {isLoading ? <LoadingBlock /> : isError || !data ? <ErrorState message={error?.message ?? '读取失败'} onRetry={() => refetch()} /> : <div className="settings-grid">
      <section className="panel settings-card settings-node"><div className="settings-title"><div className="settings-icon purple"><Server size={20} /></div><div><h2>当前节点</h2><p>正在管理的本机节点</p></div><span className="online-badge"><i />在线</span></div><dl className="settings-list"><div><dt>主机名称</dt><dd>{data.host.hostname}</dd></div><div><dt>系统平台</dt><dd>{data.host.platform}</dd></div><div><dt>持续运行</dt><dd>{formatDuration(data.host.uptimeSeconds)}</dd></div><div><dt>物理内存</dt><dd>{formatBytes(data.host.memoryTotal)}</dd></div><div><dt>管控服务</dt><dd><CheckCircle2 size={14} />API 连接正常</dd></div></dl></section>
      <section className="panel settings-card"><div className="settings-title"><div className="settings-icon green"><ShieldCheck size={20} /></div><div><h2>安全边界</h2><p>默认启用，不依赖前端自觉</p></div></div><div className="security-list"><div><KeyRound size={17} /><span><strong>登录与操作认证</strong><small>12 小时随机会话 · 登录失败限流</small></span></div><div><LockKeyhole size={17} /><span><strong>浏览器请求保护</strong><small>HttpOnly Cookie · SameSite Strict · CSRF 请求头</small></span></div><div><Network size={17} /><span><strong>订阅 SSRF 防护</strong><small>默认阻断私网与环回地址 · 限制重定向与大小</small></span></div><div><FileKey2 size={17} /><span><strong>敏感信息保护</strong><small>环境变量只写不读 · 订阅地址脱敏</small></span></div></div></section>
      <section className="panel settings-card"><div className="settings-title"><div className="settings-icon blue"><Database size={20} /></div><div><h2>数据与恢复</h2><p>简单、透明、可备份</p></div></div><div className="storage-flow"><div><Database size={20} /><span><strong>SQLite 数据库</strong><small>服务配置 · 订阅计划 · 审计事件</small></span></div><div><HardDrive size={20} /><span><strong>本地文件</strong><small>运行日志 · 原子写入的订阅文件</small></span></div><div><TimerReset size={20} /><span><strong>进程恢复</strong><small>PID + 创建时间校验 · 避免误控复用 PID</small></span></div></div><div className="settings-note">备份前建议短暂停止管控后端，并完整复制数据目录。被托管的代理进程不会因后端退出而自动停止。</div></section>
      <section className="panel settings-card"><div className="settings-title"><div className="settings-icon orange"><Github size={20} /></div><div><h2>关于 ProxyDeck</h2><p>Local-first · Open source</p></div></div><div className="about-brand"><div className="brand-mark"><Network size={22} /></div><div><strong>ProxyDeck</strong><span>Version 1.2.0 · MIT License</span></div></div><p className="about-copy">为自托管代理与订阅场景设计。无遥测、无云端依赖，所有真实状态都来自你的主机。</p><div className="about-tags"><span>React 19</span><span>FastAPI</span><span>SQLite WAL</span><span>Docker</span></div></section>
      <section className="panel settings-card account-card"><div className="settings-title"><div className="settings-icon neutral"><KeyRound size={20} /></div><div><h2>当前会话</h2><p>单操作员管理模式</p></div></div><div className="account-row"><div className="avatar">{username?.slice(0, 1).toUpperCase()}</div><div><strong>{username}</strong><span>系统管理员 · HttpOnly 会话</span></div><Button variant="secondary" onClick={doLogout}><LogOut size={16} />退出登录</Button></div></section>
    </div>}
    <div className="settings-disclaimer"><ShieldCheck size={16} /><span>生产部署请设置强密码、使用 HTTPS 反向代理，并仅向可信网络开放。环境变量修改后需重启管控后端。</span></div>
  </>;
}
