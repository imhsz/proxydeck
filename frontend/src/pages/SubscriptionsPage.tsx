import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, CheckCircle2, FileCode2, Link2, Pencil, Plus, RadioTower, RefreshCw, Trash2, XCircle } from 'lucide-react';
import { api, json } from '../lib/api';
import { formatBytes, formatDate, formatInterval, relativeTime } from '../lib/format';
import type { Subscription } from '../lib/types';
import { Badge, Button, ConfirmDialog, EmptyState, IconButton, LoadingBlock, PageHeader, Toggle } from '../components/ui';
import { ErrorState } from '../components/ErrorState';
import { SubscriptionForm } from '../components/SubscriptionForm';
import { useToast } from '../components/ToastContext';

export function SubscriptionsPage() {
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Subscription | null>(null);
  const [deleting, setDeleting] = useState<Subscription | null>(null);
  const [refreshing, setRefreshing] = useState<number | null>(null);
  const queryClient = useQueryClient();
  const { push } = useToast();
  const { data: items = [], isLoading, isError, error, refetch, isFetching } = useQuery({ queryKey: ['subscriptions'], queryFn: () => api<Subscription[]>('/subscriptions'), refetchInterval: 10_000 });
  const invalidate = () => { queryClient.invalidateQueries({ queryKey: ['subscriptions'] }); queryClient.invalidateQueries({ queryKey: ['overview'] }); queryClient.invalidateQueries({ queryKey: ['events'] }); };
  const refresh = useMutation({
    mutationFn: async (item: Subscription) => { setRefreshing(item.id); return api<Subscription>(`/subscriptions/${item.id}/refresh`, { method: 'POST' }); },
    onSuccess: (item) => { push(`「${item.name}」已刷新${item.contentSize ? `，内容 ${formatBytes(item.contentSize)}` : ''}`); invalidate(); },
    onError: (reason) => { push(reason instanceof Error ? reason.message : '刷新失败', 'error'); invalidate(); },
    onSettled: () => setRefreshing(null),
  });
  const toggle = useMutation({
    mutationFn: (item: Subscription) => api<Subscription>(`/subscriptions/${item.id}`, json('PATCH', { autoRefresh: !item.autoRefresh })),
    onSuccess: (item) => { push(`「${item.name}」自动刷新已${item.autoRefresh ? '开启' : '关闭'}`); invalidate(); },
    onError: (reason) => push(reason instanceof Error ? reason.message : '更新失败', 'error'),
  });
  const remove = useMutation({
    mutationFn: (item: Subscription) => api<void>(`/subscriptions/${item.id}`, { method: 'DELETE' }),
    onSuccess: () => { push('订阅配置已删除，已下载文件保持不动'); setDeleting(null); invalidate(); },
    onError: (reason) => push(reason instanceof Error ? reason.message : '删除失败', 'error'),
  });

  return <>
    <PageHeader eyebrow="SUBSCRIPTION CENTER" title="订阅中心" description="自动拉取、原子更新、变化感知，让节点配置始终如新。" actions={<><Button variant="secondary" onClick={() => refetch()}><RefreshCw size={16} className={isFetching ? 'spin' : ''} />刷新状态</Button><Button onClick={() => { setEditing(null); setFormOpen(true); }}><Plus size={17} />新建订阅</Button></>} />
    <div className="subscription-summary"><div><RadioTower size={18} /><span>订阅源</span><strong>{items.length}</strong></div><div><CheckCircle2 size={18} /><span>上次刷新成功</span><strong>{items.filter((item) => item.lastStatus === 'success').length}</strong></div><div><CalendarClock size={18} /><span>自动刷新中</span><strong>{items.filter((item) => item.autoRefresh).length}</strong></div></div>
    {isLoading ? <LoadingBlock /> : isError ? <ErrorState message={error.message} onRetry={() => refetch()} /> : items.length === 0 ? <section className="panel"><EmptyState icon={<RadioTower size={27} />} title="还没有订阅源" description="添加订阅地址和安全输出路径，即可开始自动拉取。" action={<Button onClick={() => setFormOpen(true)}><Plus size={16} />添加第一个订阅</Button>} /></section> : <div className="subscription-grid">
      {items.map((item) => <article className="subscription-card" key={item.id}>
        <div className="subscription-head"><div className="subscription-icon"><FileCode2 size={22} /></div><div><h3>{item.name}</h3><Badge tone={item.lastStatus === 'success' ? 'success' : item.lastStatus === 'error' ? 'danger' : 'neutral'} dot>{item.lastStatus === 'success' ? '刷新成功' : item.lastStatus === 'error' ? '刷新失败' : '等待首次刷新'}</Badge></div><div className="subscription-actions"><IconButton label="立即刷新" disabled={refreshing !== null} onClick={() => refresh.mutate(item)}><RefreshCw size={17} className={refreshing === item.id ? 'spin' : ''} /></IconButton><IconButton label="编辑订阅" onClick={() => { setEditing(item); setFormOpen(true); }}><Pencil size={16} /></IconButton><IconButton label="删除订阅" className="action-delete" onClick={() => setDeleting(item)}><Trash2 size={16} /></IconButton></div></div>
        <div className="subscription-url"><Link2 size={14} /><span title={item.maskedUrl}>{item.maskedUrl}</span></div>
        <div className="subscription-path"><span>输出文件</span><code title={item.outputPath}>{item.outputPath}</code></div>
        {item.lastError && <div className="subscription-error"><XCircle size={15} />{item.lastError}</div>}
        <dl className="subscription-meta"><div><dt>刷新周期</dt><dd>{formatInterval(item.intervalSeconds)}</dd></div><div><dt>内容大小</dt><dd>{formatBytes(item.contentSize)}</dd></div><div><dt>上次刷新</dt><dd title={formatDate(item.lastRefreshAt)}>{relativeTime(item.lastRefreshAt)}</dd></div><div><dt>下次刷新</dt><dd>{item.autoRefresh ? relativeTime(item.nextRefreshAt) : '已暂停'}</dd></div></dl>
        <div className="subscription-foot"><Toggle checked={item.autoRefresh} onChange={() => toggle.mutate(item)} label="自动刷新" disabled={toggle.isPending} /><span title={formatDate(item.lastRefreshAt)}>{item.contentHash ? `SHA-256 ${item.contentHash.slice(0, 8)}…` : '尚无内容哈希'}</span></div>
      </article>)}
    </div>}
    <div className="page-note"><CheckCircle2 size={15} />文件更新采用同目录临时文件 + 原子替换，避免代理进程读到半截配置。</div>
    <SubscriptionForm open={formOpen} subscription={editing} onClose={() => setFormOpen(false)} />
    <ConfirmDialog open={!!deleting} title="删除订阅配置？" description={`将删除「${deleting?.name ?? ''}」的自动刷新计划。为保证可回滚，已写入的订阅文件不会被删除；关联服务需另行修改。`} confirmText="删除配置" danger loading={remove.isPending} onClose={() => setDeleting(null)} onConfirm={() => deleting && remove.mutate(deleting)} />
  </>;
}
