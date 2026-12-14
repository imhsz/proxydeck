import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, CirclePlus, Network, Plus, Radar, RefreshCw, Search, Server, Trash2 } from 'lucide-react';
import { api, json } from '../lib/api';
import { formatDate } from '../lib/format';
import type { LocalSourceCandidate, ProxyNode, ProxySubscription } from '../lib/types';
import { Badge, Button, EmptyState, Field, LoadingBlock, Modal, PageHeader } from '../components/ui';
import { ErrorState } from '../components/ErrorState';
import { useToast } from '../components/ToastContext';

const kindLabel: Record<string, string> = { local_v2rayn: 'v2rayN 本地', local_clash: 'Clash 本地', url: '订阅链接' };

function SubscriptionModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [name, setName] = useState('');
  const [kind, setKind] = useState<'local_v2rayn' | 'local_clash' | 'url'>('url');
  const [location, setLocation] = useState('');
  const [interval, setInterval] = useState('3600');
  const { data: candidates = [] } = useQuery({ queryKey: ['proxy-sources'], queryFn: () => api<LocalSourceCandidate[]>('/proxy-sources/detect'), enabled: open });
  const mutation = useMutation({
    mutationFn: () => api<ProxySubscription>('/proxy-subscriptions', json('POST', { name, kind, location, autoRefresh: kind === 'url', refreshIntervalSeconds: Number(interval) })),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['proxy-subscriptions'] }); queryClient.invalidateQueries({ queryKey: ['proxy-sources'] }); push('节点订阅已创建，请点击刷新读取节点'); onClose(); setName(''); setLocation(''); },
  });
  return <Modal open={open} onClose={onClose} title="添加节点订阅" description="支持订阅链接与本机 v2rayN / Clash 配置库；完整链接只保存在本机数据库。" footer={<><Button variant="secondary" onClick={onClose}>取消</Button><Button onClick={() => mutation.mutate()} loading={mutation.isPending} disabled={!name.trim() || !location.trim()}>创建订阅</Button></>}>
    {candidates.filter((item) => item.exists).length > 0 && <div className="source-candidates"><strong>自动发现的本机配置</strong>{candidates.filter((item) => item.exists).map((item) => <button key={item.location} onClick={() => { setName(item.name); setKind(item.kind); setLocation(item.location); }}><Radar size={15} /><span>{item.name}</span><small>{item.location}</small><Plus size={14} /></button>)}</div>}
    <div className="form-grid"><Field label="订阅名称" required><input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：主用节点订阅" /></Field><Field label="来源类型" required><select value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}><option value="url">订阅链接</option><option value="local_v2rayn">v2rayN 配置库</option><option value="local_clash">Clash 配置</option></select></Field><Field label={kind === 'url' ? '订阅链接' : '本地路径'} required className="span-2"><input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={kind === 'url' ? 'https://provider.example.com/subscribe' : '/path/to/guiNDB.db'} /></Field><Field label="刷新间隔（秒）" hint="最短 60 秒"><input type="number" min="60" value={interval} onChange={(event) => setInterval(event.target.value)} /></Field></div>
    {mutation.isError && <div className="form-error">{mutation.error.message}</div>}
  </Modal>;
}

function NodePortModal({ node, onClose }: { node: ProxyNode; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [name, setName] = useState(node.remark.replace(/[|]/g, '-').trim().slice(0, 60));
  const [port, setPort] = useState('10822');
  const [healthCheck, setHealthCheck] = useState<'none' | 'tcp' | 'http'>('tcp');
  const [autoRestart, setAutoRestart] = useState(true);
  const [start, setStart] = useState(true);
  const mutation = useMutation({
    mutationFn: () => api(`/proxy-nodes/${node.id}/service`, json('POST', { name, port: Number(port), healthCheck, autoRestart, start })),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['proxy-nodes'] }); queryClient.invalidateQueries({ queryKey: ['services'] }); queryClient.invalidateQueries({ queryKey: ['overview'] }); queryClient.invalidateQueries({ queryKey: ['events'] }); push(`已从「${node.remark}」创建代理端口 ${port}`); onClose(); },
  });
  return <Modal open onClose={onClose} title="从节点创建代理端口" description="生成独立 600 权限配置并交给 ProxyDeck 托管；原订阅节点不会被修改。" footer={<><Button variant="secondary" onClick={onClose}>取消</Button><Button onClick={() => mutation.mutate()} loading={mutation.isPending} disabled={!name.trim() || !port}>{start ? '创建并启动' : '仅创建配置'}</Button></>}>
    <div className="node-target"><Network size={20} /><div><strong>{node.remark}</strong><span>{node.protocol.toUpperCase()} · {node.addressMasked}:{node.port} · {node.subscriptionName}</span></div></div>
    <div className="form-grid"><Field label="服务名称" required><input value={name} onChange={(event) => setName(event.target.value)} /></Field><Field label="本地监听端口" required><input type="number" min="1" max="65535" value={port} onChange={(event) => setPort(event.target.value)} /></Field><Field label="健康检查"><select value={healthCheck} onChange={(event) => setHealthCheck(event.target.value as typeof healthCheck)}><option value="none">仅进程存活</option><option value="tcp">TCP 端口</option><option value="http">HTTP 请求</option></select></Field><Field label="启动行为"><select value={start ? 'start' : 'create'} onChange={(event) => setStart(event.target.value === 'start')}><option value="start">创建后立即启动</option><option value="create">仅创建配置</option></select></Field></div>
    <label className="inline-check"><input type="checkbox" checked={autoRestart} onChange={(event) => setAutoRestart(event.target.checked)} />异常退出后自动重启</label>
    {mutation.isError && <div className="form-error">{mutation.error.message}</div>}
  </Modal>;
}

export function ProxyNodesPage() {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [subscriptionOpen, setSubscriptionOpen] = useState(false);
  const [creatingNode, setCreatingNode] = useState<ProxyNode | null>(null);
  const [subscriptionId, setSubscriptionId] = useState('');
  const [tag, setTag] = useState('');
  const [query, setQuery] = useState('');
  const subscriptions = useQuery({ queryKey: ['proxy-subscriptions'], queryFn: () => api<ProxySubscription[]>('/proxy-subscriptions'), refetchInterval: 10000 });
  const suffix = `${subscriptionId ? `subscriptionId=${subscriptionId}&` : ''}${tag ? `tag=${encodeURIComponent(tag)}&` : ''}${query ? `query=${encodeURIComponent(query)}` : ''}`;
  const nodes = useQuery({ queryKey: ['proxy-nodes', subscriptionId, tag, query], queryFn: () => api<ProxyNode[]>(`/proxy-nodes${suffix ? `?${suffix}` : ''}`), refetchInterval: 10000 });
  const refresh = useMutation({ mutationFn: (id: number) => api<ProxySubscription>(`/proxy-subscriptions/${id}/refresh`, { method: 'POST' }), onSuccess: (data) => { queryClient.invalidateQueries({ queryKey: ['proxy-subscriptions'] }); queryClient.invalidateQueries({ queryKey: ['proxy-nodes'] }); push(`「${data.name}」刷新完成：${data.nodeCount} 个节点`); } });
  const remove = useMutation({ mutationFn: (id: number) => api(`/proxy-subscriptions/${id}`, { method: 'DELETE' }), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['proxy-subscriptions'] }); queryClient.invalidateQueries({ queryKey: ['proxy-nodes'] }); push('节点订阅已删除'); } });
  const filtered = useMemo(() => nodes.data ?? [], [nodes.data]);
  return <>
    <PageHeader eyebrow="NODE LIBRARY" title="节点订阅库" description="订阅 → 节点 → 服务：从真实 v2rayN / Clash 配置读取节点，按需开启独立代理端口。" actions={<><Button variant="secondary" onClick={() => subscriptions.refetch()}><RefreshCw size={16} className={subscriptions.isFetching ? 'spin' : ''} />刷新</Button><Button onClick={() => setSubscriptionOpen(true)}><CirclePlus size={16} />添加订阅</Button></>} />
    <div className="inline-stats"><span><Network size={14} />订阅 <strong>{subscriptions.data?.length ?? '—'}</strong></span><span><Server size={14} />节点 <strong>{filtered.length}</strong></span><span><Activity size={14} />已建服务 <strong>{filtered.filter((item) => item.serviceId).length}</strong></span></div>
    <section className="panel"><div className="section-heading"><div><h2>订阅源</h2><p>自动发现本机配置，也支持手动录入订阅链接。</p></div></div>{subscriptions.isLoading ? <LoadingBlock /> : subscriptions.isError ? <ErrorState message={subscriptions.error.message} onRetry={() => subscriptions.refetch()} /> : subscriptions.data?.length === 0 ? <EmptyState icon={<Network size={24} />} title="还没有节点订阅" description="添加一个 v2rayN / Clash 本地配置或订阅链接，刷新后即可看到节点。" action={<Button onClick={() => setSubscriptionOpen(true)}><Plus size={15} />添加订阅</Button>} /> : <div className="table-wrap"><table className="data-table"><thead><tr><th>订阅</th><th>类型</th><th>位置</th><th>节点</th><th>状态</th><th>最近刷新</th><th>操作</th></tr></thead><tbody>{subscriptions.data?.map((item) => <tr key={item.id}><td><strong>{item.name}</strong></td><td><Badge tone="info">{kindLabel[item.kind]}</Badge></td><td><code title={item.maskedLocation}>{item.maskedLocation}</code></td><td><strong>{item.nodeCount}</strong></td><td><Badge tone={item.lastStatus === 'success' ? 'success' : item.lastStatus === 'error' ? 'danger' : 'neutral'} dot>{item.lastStatus}</Badge>{item.lastError && <span className="sub-status">{item.lastError}</span>}</td><td>{item.lastRefreshAt ? formatDate(item.lastRefreshAt) : '—'}</td><td><div className="row-actions"><Button variant="secondary" className="compact" onClick={() => refresh.mutate(item.id)} loading={refresh.isPending}>刷新</Button><Button variant="ghost" className="compact danger" onClick={() => { if (window.confirm(`删除订阅「${item.name}」？其节点会一并移除，已创建的服务会保留。`)) remove.mutate(item.id); }}><Trash2 size={14} /></Button></div></td></tr>)}</tbody></table></div>}</section>
    <section className="panel"><div className="table-toolbar"><div className="search-box"><Search size={17} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索节点名称、协议…" aria-label="搜索节点" /></div><div className="filters"><select value={subscriptionId} onChange={(event) => setSubscriptionId(event.target.value)} aria-label="按订阅筛选"><option value="">全部订阅</option>{subscriptions.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select><select value={tag} onChange={(event) => setTag(event.target.value)} aria-label="按标签筛选"><option value="">全部标签</option><option value="下载">下载</option><option value="低倍率">低倍率</option><option value="IEPL">IEPL</option></select></div></div>
      {nodes.isLoading ? <LoadingBlock /> : nodes.isError ? <ErrorState message={nodes.error.message} onRetry={() => nodes.refetch()} /> : filtered.length === 0 ? <EmptyState icon={<Radar size={24} />} title="没有匹配节点" description="刷新订阅后节点会出现在这里。" /> : <div className="table-wrap"><table className="data-table"><thead><tr><th>节点</th><th>订阅</th><th>协议</th><th>地址 / 端口</th><th>标签</th><th>倍率</th><th>服务</th><th>操作</th></tr></thead><tbody>{filtered.map((node) => <tr key={node.id}><td><strong>{node.remark}</strong><span className="sub-status">{node.nodeKey.slice(0, 12)}</span></td><td>{node.subscriptionName}</td><td><Badge tone="purple">{node.protocol.toUpperCase()}</Badge></td><td><code>{node.addressMasked}:{node.port}</code><span className="sub-status">{node.network} · {node.tls}</span></td><td><div className="port-tags">{node.tags.map((item) => <code key={item}>{item}</code>)}</div></td><td>{node.multiplier ? `x${node.multiplier}` : '—'}</td><td>{node.serviceId ? <Badge tone="success" dot>#{node.serviceId} {node.serviceStatus}</Badge> : <span className="muted">未开启</span>}</td><td><Button variant="secondary" className="compact" onClick={() => setCreatingNode(node)}><Plus size={14} />开端口</Button></td></tr>)}</tbody></table></div>}
    </section>
    <SubscriptionModal open={subscriptionOpen} onClose={() => setSubscriptionOpen(false)} />
    {creatingNode && <NodePortModal node={creatingNode} onClose={() => setCreatingNode(null)} />}
  </>;
}
