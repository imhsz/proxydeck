import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, Plus, Radar, RefreshCw, Search, ShieldCheck, TerminalSquare } from 'lucide-react';
import { api } from '../lib/api';
import type { DiscoveredProcess, Overview, Service } from '../lib/types';
import { Button, ConfirmDialog, PageHeader, LoadingBlock } from '../components/ui';
import { ErrorState } from '../components/ErrorState';
import { ServiceTable } from '../components/ServiceTable';
import { ServiceForm } from '../components/ServiceForm';
import { LogsModal } from '../components/LogsModal';
import { RebindModal } from '../components/RebindModal';
import { ProcessDiscoveryModal } from '../components/ProcessDiscoveryModal';
import { CliHelpModal } from '../components/CliHelpModal';
import { useToast } from '../components/ToastContext';

export function ServicesPage() {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [mode, setMode] = useState('all');
  const [formOpen, setFormOpen] = useState(false);
  const [discoveryOpen, setDiscoveryOpen] = useState(() => new URLSearchParams(window.location.search).get('discover') === '1');
  const [cliOpen, setCliOpen] = useState(false);
  const [adopting, setAdopting] = useState<DiscoveredProcess | null>(null);
  const [editing, setEditing] = useState<Service | null>(null);
  const [deleting, setDeleting] = useState<Service | null>(null);
  const [logs, setLogs] = useState<Service | null>(null);
  const [rebinding, setRebinding] = useState<Service | null>(null);
  const [busy, setBusy] = useState('');
  const queryClient = useQueryClient();
  const { push } = useToast();
  const { data: services = [], isLoading, isError, error, refetch, isFetching } = useQuery({ queryKey: ['services'], queryFn: () => api<Service[]>('/services'), refetchInterval: 3000 });
  const { data: overview } = useQuery({ queryKey: ['overview'], queryFn: () => api<Overview>('/overview'), refetchInterval: 5000 });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['services'] });
    queryClient.invalidateQueries({ queryKey: ['processes'] });
    queryClient.invalidateQueries({ queryKey: ['overview'] });
    queryClient.invalidateQueries({ queryKey: ['events'] });
  };
  const actionMutation = useMutation({
    mutationFn: async ({ service, action }: { service: Service; action: 'start' | 'stop' | 'restart' }) => {
      setBusy(`${service.id}:${action}`);
      return api<Service>(`/services/${service.id}/${action}`, { method: 'POST' });
    },
    onSuccess: (service, { action }) => { push(`「${service.name}」${action === 'start' ? '启动' : action === 'stop' ? '停止' : '重启'}操作已完成`); invalidate(); },
    onError: (reason) => { push(reason instanceof Error ? reason.message : '操作失败', 'error'); invalidate(); },
    onSettled: () => setBusy(''),
  });
  const deleteMutation = useMutation({
    mutationFn: (service: Service) => api<void>(`/services/${service.id}`, { method: 'DELETE' }),
    onSuccess: () => { push('服务已删除'); setDeleting(null); invalidate(); },
    onError: (reason) => push(reason instanceof Error ? reason.message : '删除失败', 'error'),
  });

  const filtered = useMemo(() => services.filter((service) => {
    const query = search.trim().toLowerCase();
    const matchesSearch = !query || [service.name, service.description, service.command, String(service.port ?? '')].some((value) => value.toLowerCase().includes(query));
    const matchesStatus = status === 'all' || (status === 'active' ? ['running', 'degraded'].includes(service.status) : service.status === status);
    return matchesSearch && matchesStatus && (mode === 'all' || service.mode === mode);
  }), [services, search, status, mode]);
  const running = services.filter((item) => item.status === 'running').length;
  const healing = services.filter((item) => item.autoRestart).length;

  return <>
    <PageHeader eyebrow="PROCESS MANAGEMENT" title="进程与服务" description="区分本机真实进程与 ProxyDeck 托管服务，支持安全接管现有代理。" actions={<><Button variant="secondary" onClick={() => setCliOpen(true)}><TerminalSquare size={16} />CLI</Button><Button variant="secondary" onClick={() => setDiscoveryOpen(true)}><Radar size={16} />本机进程</Button><Button variant="secondary" onClick={() => refetch()}><RefreshCw size={16} className={isFetching ? 'spin' : ''} />刷新</Button><Button onClick={() => { setEditing(null); setAdopting(null); setFormOpen(true); }}><Plus size={17} />新建服务</Button></>} />
    <div className="inline-stats"><span><i className="stat-dot purple" />托管 <strong>{services.length}</strong> 个服务</span><span><i className="stat-dot green" /><strong>{running}</strong> 个运行正常</span><span><Radar size={14} />本机发现 <strong>{overview?.stats.discoveredProcesses ?? '—'}</strong></span><span><strong>{overview?.stats.unmanagedProxyProcesses ?? '—'}</strong> 个未托管代理</span><span><ShieldCheck size={15} /><strong>{healing}</strong> 个已开启自愈</span><span className="auto-refresh"><Activity size={14} />每 3 秒自动更新</span></div>
    <section className="panel services-panel">
      <div className="table-toolbar"><div className="search-box"><Search size={17} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="搜索名称、命令或端口…" aria-label="搜索服务" />{search && <button onClick={() => setSearch('')}>清除</button>}</div><div className="filters"><select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="按状态筛选"><option value="all">全部状态</option><option value="active">运行及异常</option><option value="running">运行中</option><option value="degraded">健康异常</option><option value="stopped">已停止</option><option value="failed">运行失败</option></select><select value={mode} onChange={(e) => setMode(e.target.value)} aria-label="按类型筛选"><option value="all">全部类型</option><option value="persistent">常驻服务</option><option value="temporary">临时实例</option></select></div></div>
      {isLoading ? <LoadingBlock /> : isError ? <ErrorState message={error.message} onRetry={() => refetch()} /> : <ServiceTable services={filtered} busy={busy} onAction={(service, action) => actionMutation.mutate({ service, action })} onEdit={(service) => { setAdopting(null); setEditing(service); setFormOpen(true); }} onDelete={setDeleting} onRebind={setRebinding} onLogs={setLogs} onCreate={() => { setAdopting(null); setEditing(null); setFormOpen(true); }} />}
      {!isLoading && !isError && filtered.length > 0 && <div className="table-footer">显示 {filtered.length} / {services.length} 个服务<span>数据每 3 秒刷新</span></div>}
    </section>
    <ServiceForm open={formOpen} service={editing} process={adopting} onClose={() => { setFormOpen(false); setAdopting(null); }} />
    <ProcessDiscoveryModal open={discoveryOpen} onClose={() => setDiscoveryOpen(false)} onAdopt={(process) => { setDiscoveryOpen(false); setEditing(null); setAdopting(process); setFormOpen(true); }} />
    <CliHelpModal open={cliOpen} onClose={() => setCliOpen(false)} />
    <LogsModal service={logs} onClose={() => setLogs(null)} />
    {rebinding && <RebindModal service={rebinding} onClose={() => setRebinding(null)} />}
    <ConfirmDialog open={!!deleting} title="删除服务？" description={`将先停止「${deleting?.name ?? ''}」及其子进程，再删除配置。运行日志与审计记录会保留，此操作不可撤销。`} confirmText="停止并删除" danger loading={deleteMutation.isPending} onClose={() => setDeleting(null)} onConfirm={() => deleting && deleteMutation.mutate(deleting)} />
  </>;
}
