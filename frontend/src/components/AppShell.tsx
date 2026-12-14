import { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Activity, Bell, Boxes, ChevronDown, CircleUserRound, FileClock, Gauge, Menu, Network, RadioTower, Settings, X, Zap } from 'lucide-react';
import { api } from '../lib/api';
import type { Overview } from '../lib/types';
import { useAuth } from './AuthContext';
import { IconButton } from './ui';

const navigation = [
  { to: '/', label: '运行概览', icon: Gauge, end: true },
  { to: '/services', label: '进程与服务', icon: Boxes },
  { to: '/node-library', label: '节点订阅库', icon: Network },
  { to: '/subscriptions', label: '配置订阅', icon: RadioTower },
  { to: '/events', label: '审计日志', icon: FileClock },
];

const pageNames: Record<string, string> = {
  '/': '运行概览', '/services': '进程与服务', '/node-library': '节点订阅库', '/subscriptions': '配置订阅', '/events': '审计日志', '/settings': '系统设置',
};

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [userOpen, setUserOpen] = useState(false);
  const { username, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const { data, isError } = useQuery({ queryKey: ['overview'], queryFn: () => api<Overview>('/overview'), refetchInterval: 10_000 });

  const doLogout = async () => { await logout(); navigate('/login', { replace: true }); };

  return (
    <div className="app-shell">
      {mobileOpen && <button className="sidebar-scrim" aria-label="关闭导航" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="brand"><div className="brand-mark"><Zap size={21} fill="currentColor" /></div><div><strong>ProxyDeck</strong><span>CONTROL CENTER</span></div><IconButton label="关闭导航" className="sidebar-close" onClick={() => setMobileOpen(false)}><X size={19} /></IconButton></div>
        <div className="workspace-chip"><div className="workspace-icon">PD</div><div><strong>本机工作区</strong><span>{data?.host.hostname ?? '正在连接主机'}</span></div><ChevronDown size={15} /></div>
        <nav className="main-nav" aria-label="主导航">
          <span className="nav-section-title">工作台</span>
          {navigation.map(({ to, label, icon: Icon, end }) => <NavLink key={to} to={to} end={end} onClick={() => setMobileOpen(false)} className={({ isActive }) => isActive ? 'active' : ''}><Icon size={19} /><span>{label}</span>{to === '/services' && data ? <i className="nav-count">{data.stats.total}</i> : null}</NavLink>)}
          <span className="nav-section-title nav-second">系统</span>
          <NavLink to="/settings" onClick={() => setMobileOpen(false)} className={({ isActive }) => isActive ? 'active' : ''}><Settings size={19} /><span>系统设置</span></NavLink>
        </nav>
        <div className="sidebar-bottom">
          <div className="daemon-card"><div className="daemon-icon"><Activity size={18} /></div><div><strong>管控守护进程</strong><span><i className={isError ? 'offline' : !data ? 'pending' : ''} />{isError ? '连接异常' : !data ? '正在连接' : '运行正常'}</span></div></div>
          <div className="sidebar-user">
            <button type="button" onClick={() => setUserOpen(!userOpen)} aria-expanded={userOpen}><div className="avatar">{username?.slice(0, 1).toUpperCase() ?? 'A'}</div><div><strong>{username ?? 'admin'}</strong><span>系统管理员</span></div><ChevronDown size={15} /></button>
            {userOpen && <div className="user-menu"><button onClick={() => { navigate('/settings'); setUserOpen(false); }}><CircleUserRound size={16} />账号与设置</button><button onClick={doLogout}>退出登录</button></div>}
          </div>
        </div>
      </aside>
      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left"><IconButton label="打开导航" className="mobile-menu" onClick={() => setMobileOpen(true)}><Menu size={20} /></IconButton><span className="topbar-path">ProxyDeck <b>/</b> <strong>{pageNames[location.pathname] ?? '管理台'}</strong></span></div>
          <div className="topbar-right"><span className={`connection-pill ${isError ? 'is-error' : ''}`}><i />{isError ? '服务离线' : !data ? '正在连接' : '实时同步'}</span><IconButton label="通知" onClick={() => navigate('/events')}><Bell size={19} /><i className="notification-dot" /></IconButton></div>
        </header>
        <main className="page-content"><Outlet /></main>
        <footer className="app-footer"><span>ProxyDeck v1.2.0</span><span>真实状态 · 本地掌控 · 开源可控</span></footer>
      </div>
    </div>
  );
}
