import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, CircleAlert, FileClock, Info, RefreshCw, Search, ShieldAlert } from 'lucide-react';
import { api } from '../lib/api';
import { formatDate, relativeTime } from '../lib/format';
import { eventTypeLabels } from '../lib/status';
import type { AuditEvent } from '../lib/types';
import { Badge, Button, EmptyState, LoadingBlock, PageHeader } from '../components/ui';
import { ErrorState } from '../components/ErrorState';

export function EventsPage() {
  const [search, setSearch] = useState('');
  const [severity, setSeverity] = useState('all');
  const { data: events = [], isLoading, isError, error, refetch, isFetching } = useQuery({ queryKey: ['events'], queryFn: () => api<AuditEvent[]>('/events?limit=300'), refetchInterval: 8000 });
  const filtered = useMemo(() => events.filter((event) => {
    const matchesSeverity = severity === 'all' || event.severity === severity;
    const query = search.toLowerCase().trim();
    return matchesSeverity && (!query || `${event.message} ${event.type}`.toLowerCase().includes(query));
  }), [events, search, severity]);
  return <>
    <PageHeader eyebrow="AUDIT TRAIL" title="审计日志" description="每一次启停、配置变更和订阅刷新，都有迹可循。" actions={<Button variant="secondary" onClick={() => refetch()}><RefreshCw size={16} className={isFetching ? 'spin' : ''} />刷新日志</Button>} />
    <div className="event-stats"><span><Info size={16} />信息 <strong>{events.filter((e) => e.severity === 'info').length}</strong></span><span><CheckCircle2 size={16} />成功 <strong>{events.filter((e) => e.severity === 'success').length}</strong></span><span><ShieldAlert size={16} />警告 <strong>{events.filter((e) => e.severity === 'warning').length}</strong></span><span><CircleAlert size={16} />错误 <strong>{events.filter((e) => e.severity === 'error').length}</strong></span></div>
    <section className="panel events-panel"><div className="table-toolbar"><div className="search-box"><Search size={17} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="搜索事件内容或类型…" aria-label="搜索审计事件" /></div><select value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="all">全部级别</option><option value="info">信息</option><option value="success">成功</option><option value="warning">警告</option><option value="error">错误</option></select></div>
      {isLoading ? <LoadingBlock /> : isError ? <ErrorState message={error.message} onRetry={() => refetch()} /> : filtered.length === 0 ? <EmptyState icon={<FileClock size={26} />} title="暂无匹配事件" description="系统操作与自愈事件会持久记录在这里。" /> : <div className="audit-list">{filtered.map((event) => <div className="audit-row" key={event.id}><div className={`audit-severity ${event.severity}`}>{event.severity === 'success' ? <CheckCircle2 size={18} /> : event.severity === 'error' || event.severity === 'warning' ? <CircleAlert size={18} /> : <Info size={18} />}</div><div className="audit-content"><div><strong>{eventTypeLabels[event.type.replace('.', '_')] ?? eventTypeLabels[event.type] ?? event.type}</strong><Badge tone={event.severity === 'error' ? 'danger' : event.severity === 'warning' ? 'warning' : event.severity === 'success' ? 'success' : 'neutral'}>{event.severity.toUpperCase()}</Badge>{event.serviceId && <span>服务 #{event.serviceId}</span>}</div><p>{event.message}</p></div><div className="audit-time"><strong>{relativeTime(event.createdAt)}</strong><span>{formatDate(event.createdAt)}</span></div></div>)}</div>}
      <div className="table-footer">最多读取最近 300 条记录<span>凭证与环境变量值不会写入审计日志</span></div>
    </section>
  </>;
}
