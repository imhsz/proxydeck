import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Save } from 'lucide-react';
import { api, json } from '../lib/api';
import type { Subscription, SubscriptionPayload } from '../lib/types';
import { useToast } from './ToastContext';
import { Button, Field, Modal, Toggle } from './ui';

export function SubscriptionForm({ open, subscription, onClose }: { open: boolean; subscription: Subscription | null; onClose: () => void }) {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [outputPath, setOutputPath] = useState('');
  const [intervalSeconds, setIntervalSeconds] = useState(3600);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshNow, setRefreshNow] = useState(true);
  const [error, setError] = useState('');
  const { push } = useToast();
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!open) return;
    setName(subscription?.name ?? ''); setUrl(''); setOutputPath(subscription?.outputPath ?? '');
    setIntervalSeconds(subscription?.intervalSeconds ?? 3600); setAutoRefresh(subscription?.autoRefresh ?? true);
    setRefreshNow(true); setError('');
  }, [open, subscription]);
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['subscriptions'] });
    queryClient.invalidateQueries({ queryKey: ['services'] });
    queryClient.invalidateQueries({ queryKey: ['events'] });
  };
  const mutation = useMutation({
    mutationFn: async (payload: SubscriptionPayload) => {
      const saved = await api<Subscription>(subscription ? `/subscriptions/${subscription.id}` : '/subscriptions', json(subscription ? 'PATCH' : 'POST', payload));
      if (refreshNow) return api<Subscription>(`/subscriptions/${saved.id}/refresh`, { method: 'POST' });
      return saved;
    },
    onSuccess: (saved) => { push(`订阅「${saved.name}」已${refreshNow ? '保存并刷新' : '保存'}`); invalidate(); onClose(); },
    onError: (reason) => { setError(reason instanceof Error ? reason.message : '保存失败'); invalidate(); },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault(); setError('');
    if (!subscription && !url.trim()) { setError('请填写订阅地址。'); return; }
    if (url && !/^https?:\/\//i.test(url)) { setError('订阅地址仅支持 http:// 或 https://。'); return; }
    const payload: SubscriptionPayload = { name: name.trim(), outputPath: outputPath.trim(), intervalSeconds, autoRefresh };
    if (url.trim()) payload.url = url.trim();
    mutation.mutate(payload);
  };
  return <Modal open={open} onClose={onClose} title={subscription ? '编辑订阅' : '新建订阅'} description="订阅内容将通过安全校验后原子写入目标文件。" footer={<><Button variant="secondary" onClick={onClose}>取消</Button><Button type="submit" form="subscription-form" loading={mutation.isPending}>{refreshNow ? <RefreshCw size={16} /> : <Save size={16} />}{refreshNow ? '保存并刷新' : '保存配置'}</Button></>}>
    <form id="subscription-form" className="subscription-form" onSubmit={submit}>
      <Field label="订阅名称" required><input value={name} onChange={(e) => setName(e.target.value)} placeholder="例如：主用节点订阅" required maxLength={100} /></Field>
      <Field label="订阅地址" required={!subscription} hint={subscription ? '留空则保留原地址；完整地址不会被接口回显' : '地址中的密钥不会显示在列表或写入审计日志'}><input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={subscription ? '留空保留原订阅地址' : 'https://provider.example.com/subscribe?token=…'} required={!subscription} /></Field>
      <Field label="输出文件路径" required hint="可只填文件名使用默认订阅目录；绝对路径必须位于后端允许的写入目录内"><input value={outputPath} onChange={(e) => setOutputPath(e.target.value)} placeholder="main.yaml（默认写入订阅目录）" required /></Field>
      <div className="form-grid"><Field label="自动刷新间隔"><select value={intervalSeconds} onChange={(e) => setIntervalSeconds(Number(e.target.value))}><option value={300}>每 5 分钟</option><option value={900}>每 15 分钟</option><option value={3600}>每 1 小时</option><option value={21600}>每 6 小时</option><option value={86400}>每 24 小时</option></select></Field><div className="security-note"><strong>安全拉取</strong><span>最大 5 MB · 限制重定向 · 默认阻断内网地址</span></div></div>
      <Toggle checked={autoRefresh} onChange={setAutoRefresh} label="按计划自动刷新" description="后台调度器会依据上次刷新时间计算下一次执行" />
      <Toggle checked={refreshNow} onChange={setRefreshNow} label="保存后立即刷新一次" description="若关联服务开启联动，仅内容变化时才重启" />
      {error && <div className="form-error" role="alert">{error}</div>}
    </form>
  </Modal>;
}
