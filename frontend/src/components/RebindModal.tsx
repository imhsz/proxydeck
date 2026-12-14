import { useMemo } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link2, Radar } from 'lucide-react';
import { api, json } from '../lib/api';
import { formatDate } from '../lib/format';
import type { DiscoveredProcess, Service } from '../lib/types';
import { Badge, Button, EmptyState, LoadingBlock, Modal } from './ui';
import { ErrorState } from './ErrorState';
import { useToast } from './ToastContext';

export function RebindModal({ service, onClose }: { service: Service; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const { data: processes = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['processes', service.port],
    queryFn: () => api<DiscoveredProcess[]>(`/processes?query=${service.port}`),
    refetchInterval: 3000,
  });
  const candidates = useMemo(
    () => processes.filter((item) => item.ports.includes(service.port ?? -1)),
    [processes, service.port],
  );
  const mutation = useMutation({
    mutationFn: (process: DiscoveredProcess) =>
      api<Service>(
        `/services/${service.id}/rebind`,
        json('POST', { pid: process.pid, processCreateTime: process.createTime }),
      ),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['processes'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['events'] });
      push(`「${updated.name}」已重绑到 PID ${updated.pid}，未启动新进程`);
      onClose();
    },
  });
  return (
    <Modal
      open
      onClose={onClose}
      title="重绑现有进程"
      description={`服务「${service.name}」配置端口 ${service.port ?? '—'}。选择已经监听该端口的真实进程，只登记监控，不发送启动或停止信号。`}
      footer={<><Button variant="secondary" onClick={onClose}>取消</Button></>}
    >
      {isLoading ? <LoadingBlock label="正在读取真实监听进程…" /> : isError ? <ErrorState message={error.message} onRetry={() => refetch()} /> : candidates.length === 0 ? <EmptyState icon={<Radar size={24} />} title="没有找到监听该端口的进程" description="确认代理进程仍在运行，或关闭其他占用端口的程序。" /> : <div className="rebind-list">{candidates.map((process) => <div key={process.pid} className="rebind-candidate"><div className="rebind-icon"><Link2 size={17} /></div><div><strong>{process.name}<span>PID {process.pid}</span></strong><span>{process.executable ?? '无权读取路径'}</span><small>启动于 {formatDate(new Date(process.createTime * 1000).toISOString())} · 监听 {process.ports.map((port) => `:${port}`).join('、')}</small></div><div>{process.adoptable ? <Badge tone="success" dot>可重绑</Badge> : <Badge tone="neutral">{process.reason ?? '不可重绑'}</Badge>}</div><Button variant="secondary" className="compact" disabled={!process.adoptable || mutation.isPending} loading={mutation.isPending} onClick={() => mutation.mutate(process)}>重绑</Button></div>)}</div>}
      {mutation.isError && <div className="form-error">{mutation.error.message}</div>}
    </Modal>
  );
}
