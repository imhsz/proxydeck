import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Boxes, CheckCircle2, Radar, RefreshCw, Search, ShieldBan } from 'lucide-react';
import { api } from '../lib/api';
import { formatBytes, formatDate } from '../lib/format';
import type { DiscoveredProcess } from '../lib/types';
import { Badge, Button, EmptyState, IconButton, LoadingBlock, Modal } from './ui';
import { ErrorState } from './ErrorState';

export function ProcessDiscoveryModal({ open, onClose, onAdopt }: { open: boolean; onClose: () => void; onAdopt: (process: DiscoveredProcess) => void }) {
  const [search, setSearch] = useState('');
  const [proxyOnly, setProxyOnly] = useState(false);
  const [unmanagedOnly, setUnmanagedOnly] = useState(true);
  const { data: processes = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['processes'], queryFn: () => api<DiscoveredProcess[]>('/processes'),
    enabled: open, refetchInterval: open ? 5000 : false,
  });
  const filtered = useMemo(() => processes.filter((process) => {
    if (proxyOnly && process.kind !== 'proxy') return false;
    if (unmanagedOnly && process.managed) return false;
    const query = search.trim().toLowerCase();
    return !query || `${process.pid} ${process.name} ${process.executable ?? ''} ${process.ports.join(' ')}`.toLowerCase().includes(query);
  }), [processes, search, proxyOnly, unmanagedOnly]);
  const unmanaged = processes.filter((item) => !item.managed).length;
  const proxies = processes.filter((item) => item.kind === 'proxy').length;
  return <Modal open={open} onClose={onClose} title="本机进程发现" description="来自操作系统实时连接与进程信息；登记数不再代表本机总数。" wide footer={<><span className="modal-foot-note">每 5 秒刷新 · 接管前不会向进程发送任何信号</span><Button variant="secondary" onClick={onClose}>关闭</Button></>}>
    <div className="discovery-summary"><div><Radar size={18} /><span>本机监听进程</span><strong>{processes.length}</strong></div><div><Boxes size={18} /><span>识别为代理</span><strong>{proxies}</strong></div><div><CheckCircle2 size={18} /><span>尚未托管</span><strong>{unmanaged}</strong></div></div>
    <div className="discovery-toolbar"><div className="search-box"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索 PID、名称、路径或端口…" aria-label="搜索本机进程" /></div><IconButton label="刷新本机进程" onClick={() => refetch()}><RefreshCw size={17} className={isFetching ? 'spin' : ''} /></IconButton></div>
    <div className="discovery-filters"><label><input type="checkbox" checked={unmanagedOnly} onChange={(event) => setUnmanagedOnly(event.target.checked)} />仅未托管</label><label><input type="checkbox" checked={proxyOnly} onChange={(event) => setProxyOnly(event.target.checked)} />仅常见代理</label><span>显示 {filtered.length} / {processes.length} 个真实进程</span></div>
    {isLoading ? <LoadingBlock label="正在读取系统真实监听连接…" /> : isError ? <ErrorState message={error.message} onRetry={() => refetch()} /> : filtered.length === 0 ? <EmptyState icon={<Radar size={25} />} title="没有匹配进程" description="可以关闭筛选，或检查后端是否拥有读取系统连接的权限。" /> : <div className="table-wrap discovery-table-wrap"><table className="data-table discovery-table"><thead><tr><th>进程</th><th>监听端口</th><th>资源</th><th>托管状态</th><th>操作</th></tr></thead><tbody>{filtered.map((process) => <tr key={process.pid}>
      <td><div className="discovered-name"><div className={`process-kind-icon ${process.kind}`}><Radar size={16} /></div><div><strong>{process.name}<span>PID {process.pid}</span></strong><span title={process.executable ?? undefined}>{process.executable ?? '无权读取可执行文件'}</span><small>启动于 {formatDate(new Date(process.createTime * 1000).toISOString())}</small></div></div></td>
      <td><div className="port-tags">{process.ports.slice(0, 5).map((port) => <code key={port}>:{port}</code>)}{process.ports.length > 5 && <span>+{process.ports.length - 5}</span>}</div></td>
      <td><div className="resource-cell"><span>CPU <strong>{process.cpuPercent.toFixed(1)}%</strong></span><span>内存 <strong>{formatBytes(process.memoryBytes)}</strong></span></div></td>
      <td>{process.managed ? <Badge tone="success" dot>已托管 #{process.serviceId}</Badge> : <Badge tone={process.kind === 'proxy' ? 'info' : process.kind === 'system' ? 'neutral' : 'warning'} dot>{process.kind === 'proxy' ? '代理进程' : process.kind === 'system' ? '系统进程' : '未托管'}</Badge>}{process.reason && !process.managed && <span className="sub-status" title={process.reason}>{process.reason}</span>}</td>
      <td>{process.managed ? <span className="muted">监管中</span> : process.adoptable ? <Button variant="secondary" className="adopt-button" onClick={() => onAdopt(process)}>接管</Button> : <span className="protected-process" title={process.reason ?? undefined}><ShieldBan size={14} />保护</span>}</td>
    </tr>)}</tbody></table></div>}
    <div className="discovery-safety"><ShieldBan size={15} /><span>系统关键进程与 ProxyDeck 自身禁止接管。接管只登记真实 PID 与启动信息；后续停止、重启必须由你明确执行。</span></div>
  </Modal>;
}
