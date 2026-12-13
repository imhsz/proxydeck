import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { Activity, ArrowRight, Boxes, CheckCircle2, ChevronRight, CircleAlert, Clock3, Cpu, EthernetPort, FileClock, MemoryStick, Plus, Radar, RadioTower, RefreshCw, Server, ShieldCheck, Zap } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../lib/api';
import type { AuditEvent, Overview, Service } from '../lib/types';
import { formatBytes, formatDate, formatDuration, relativeTime } from '../lib/format';
import { eventTypeLabels } from '../lib/status';
import { Button, EmptyState, LoadingBlock, PageHeader, StatusBadge } from '../components/ui';
import { ErrorState } from '../components/ErrorState';
import { ServiceForm } from '../components/ServiceForm';

export function OverviewPage() {
  const [metric, setMetric] = useState<'cpu' | 'memory'>('cpu');
  const [formOpen, setFormOpen] = useState(false);
  const navigate = useNavigate();
  const overviewQuery = useQuery({ queryKey: ['overview'], queryFn: () => api<Overview>('/overview'), refetchInterval: 5000 });
  const servicesQuery = useQuery({ queryKey: ['services'], queryFn: () => api<Service[]>('/services'), refetchInterval: 5000 });
  const eventsQuery = useQuery({ queryKey: ['events', 'recent'], queryFn: () => api<AuditEvent[]>('/events?limit=6'), refetchInterval: 8000 });
  const overview = overviewQuery.data;
  const services = useMemo(() => servicesQuery.data ?? [], [servicesQuery.data]);
  const autoRestart = services.filter((item) => item.autoRestart).length;
  const healthy = services.filter((item) => item.status === 'running').length;
  const healthRatio = services.length ? Math.round(healthy / services.length * 100) : 0;
  const chartData = overview?.history.map((point) => ({ ...point, time: formatDate(point.timestamp, false) })) ?? [];

  if (overviewQuery.isLoading) return <LoadingBlock />;
  if (overviewQuery.isError || !overview) return <ErrorState message={overviewQuery.error?.message ?? '无法读取概览'} onRetry={() => overviewQuery.refetch()} />;
  const { host, stats } = overview;
  const cards = [
    { label: '托管运行服务', value: stats.running, total: `本机发现 ${stats.discoveredProcesses} 个监听进程`, icon: Boxes, tone: 'purple', foot: stats.degraded ? `${stats.degraded} 个健康异常` : `${stats.total} 个服务已纳入托管` },
    { label: '本机监听端口', value: stats.discoveredPorts, total: `${stats.unmanagedProxyProcesses} 个代理进程尚未托管`, icon: EthernetPort, tone: 'blue', foot: '来自操作系统真实连接状态' },
    { label: '自愈守护', value: autoRestart, total: `覆盖 ${services.length ? Math.round(autoRestart / services.length * 100) : 0}% 服务`, icon: ShieldCheck, tone: 'green', foot: '异常退出按退避策略恢复' },
    { label: '订阅源', value: stats.subscriptions, total: '自动或手动刷新', icon: RadioTower, tone: 'orange', foot: '内容变化可联动重启' },
  ];

  return <>
    <PageHeader eyebrow="OVERVIEW" title="运行概览" description={`${host.hostname} · 本机真实进程与托管状态，一眼掌握。`} actions={<><Button variant="secondary" onClick={() => { overviewQuery.refetch(); servicesQuery.refetch(); eventsQuery.refetch(); }}><RefreshCw size={16} className={overviewQuery.isFetching ? 'spin' : ''} />刷新</Button><Button onClick={() => setFormOpen(true)}><Plus size={17} />新建服务</Button></>} />
    {stats.adoptableProxyProcesses > 0 && <div className="discovery-banner"><div className="discovery-banner-icon"><Radar size={21} /></div><div><strong>发现 {stats.adoptableProxyProcesses} 个可安全接管的代理进程</strong><span>本机共 {stats.discoveredProcesses} 个监听进程、{stats.unmanagedProxyProcesses} 个未托管代理；只有明确接管后才会被控制。</span></div><Link to="/services?discover=1">查看并接管<ArrowRight size={15} /></Link></div>}
    {stats.discoveryError && <div className="form-error">本机进程发现不可用：{stats.discoveryError}</div>}
    <div className="stat-grid">{cards.map(({ label, value, total, icon: Icon, tone, foot }) => <article className={`stat-card stat-${tone}`} key={label}><div className="stat-card-top"><div className="stat-icon"><Icon size={21} /></div><span className="stat-live"><i />LIVE</span></div><div className="stat-value">{value}</div><h3>{label}</h3><p>{total}</p><div className="stat-foot">{foot}</div></article>)}</div>
    <div className="overview-middle">
      <section className="panel chart-panel"><div className="panel-heading"><div><h2>系统资源</h2><p>最近 {chartData.length} 次采样 · 每 5 秒更新</p></div><div className="segmented"><button className={metric === 'cpu' ? 'active' : ''} onClick={() => setMetric('cpu')}><Cpu size={14} />CPU</button><button className={metric === 'memory' ? 'active' : ''} onClick={() => setMetric('memory')}><MemoryStick size={14} />内存</button></div></div>
        <div className="chart-value"><strong>{metric === 'cpu' ? host.cpuPercent.toFixed(1) : host.memoryPercent.toFixed(1)}<span>%</span></strong><span>{metric === 'cpu' ? '当前 CPU 使用率' : `${formatBytes(host.memoryUsed)} / ${formatBytes(host.memoryTotal)}`}</span></div>
        <div className="resource-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData} margin={{ top: 10, right: 8, bottom: 0, left: -22 }}><defs><linearGradient id="resourceFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#655cf6" stopOpacity={0.25} /><stop offset="100%" stopColor="#655cf6" stopOpacity={0.015} /></linearGradient></defs><CartesianGrid stroke="#edf0f6" strokeDasharray="4 4" vertical={false} /><XAxis dataKey="time" tick={{ fill: '#99a0b3', fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={50} /><YAxis domain={[0, 100]} tick={{ fill: '#99a0b3', fontSize: 11 }} axisLine={false} tickLine={false} ticks={[0, 25, 50, 75, 100]} /><Tooltip contentStyle={{ border: '1px solid #e7e9f1', borderRadius: 10, boxShadow: '0 8px 24px rgba(31,35,48,.08)', fontSize: 12 }} formatter={(value) => [`${Number(value).toFixed(1)}%`, metric === 'cpu' ? 'CPU' : '内存']} /><Area type="monotone" dataKey={metric === 'cpu' ? 'cpuPercent' : 'memoryPercent'} stroke="#655cf6" strokeWidth={2.5} fill="url(#resourceFill)" isAnimationActive={false} activeDot={{ r: 4, strokeWidth: 2, fill: '#fff' }} /></AreaChart></ResponsiveContainer></div>
      </section>
      <section className="panel host-panel"><div className="panel-heading"><div><h2>主机状态</h2><p>本机管控节点</p></div><span className="online-badge"><i />在线</span></div><div className="health-ring-wrap"><div className="health-ring" style={{ background: `conic-gradient(#655cf6 ${healthRatio * 3.6}deg, #edeefa 0deg)` }}><div><strong>{services.length ? healthRatio : '—'}{services.length > 0 && <span>%</span>}</strong><small>服务健康度</small></div></div></div><div className="host-details"><div><span><Server size={14} />主机名称</span><strong>{host.hostname}</strong></div><div><span><Zap size={14} />系统平台</span><strong title={host.platform}>{host.platform}</strong></div><div><span><Clock3 size={14} />持续运行</span><strong>{formatDuration(host.uptimeSeconds)}</strong></div><div><span><Activity size={14} />异常服务</span><strong className={stats.degraded ? 'text-warning' : ''}>{stats.degraded} 个</strong></div></div><Link to="/settings" className="panel-link">查看系统详情<ChevronRight size={15} /></Link></section>
    </div>
    <div className="overview-bottom">
      <section className="panel recent-services"><div className="panel-heading"><div><h2>服务动态</h2><p>实时进程与端口状态</p></div><Link to="/services">全部服务<ArrowRight size={15} /></Link></div>
        {services.length === 0 ? <EmptyState icon={<Boxes size={24} />} title="尚未托管服务，不等于本机没有服务" description={`当前发现 ${stats.discoveredProcesses} 个真实监听进程，可以先接管现有代理，也可以创建新服务。`} action={<><Button variant="secondary" onClick={() => navigate('/services?discover=1')}><Radar size={15} />查看本机进程</Button><Button onClick={() => setFormOpen(true)}><Plus size={15} />新建服务</Button></>} /> : <div className="compact-service-list">{services.slice(0, 5).map((service) => <Link to="/services" className="compact-service" key={service.id}><div className={`service-avatar ${service.status === 'running' ? 'active' : ''}`}>{service.name.slice(0, 1).toUpperCase()}</div><div className="compact-name"><strong>{service.name}</strong><span>{service.port ? `端口 :${service.port}` : '未配置端口'} · PID {service.pid ?? '—'}</span></div><div className="compact-resource"><strong>{service.cpuPercent.toFixed(1)}%</strong><span>{formatBytes(service.memoryBytes)}</span></div><StatusBadge status={service.status} /><ChevronRight size={15} /></Link>)}</div>}
      </section>
      <section className="panel recent-events"><div className="panel-heading"><div><h2>最近事件</h2><p>操作与守护审计</p></div><FileClock size={18} /></div>{eventsQuery.data?.length ? <div className="event-mini-list">{eventsQuery.data.slice(0, 5).map((event) => <div className="event-mini" key={event.id}><i className={`event-icon ${event.severity}`}>{event.severity === 'error' ? <CircleAlert size={14} /> : <CheckCircle2 size={14} />}</i><div><strong>{eventTypeLabels[event.type.replace('.', '_')] ?? eventTypeLabels[event.type] ?? event.type}</strong><p>{event.message}</p><span>{relativeTime(event.createdAt)}</span></div></div>)}</div> : <div className="mini-empty">暂无事件，操作记录会安全地留在这里。</div>}<Link to="/events" className="panel-link">查看全部审计日志<ChevronRight size={15} /></Link></section>
    </div>
    <div className="overview-tip"><ShieldCheck size={16} /><span>管控后端重启不会主动终止已托管进程，并通过 PID 与进程创建时间恢复监管。</span><button onClick={() => navigate('/settings')}>了解安全机制</button></div>
    <ServiceForm open={formOpen} service={null} onClose={() => setFormOpen(false)} />
  </>;
}
