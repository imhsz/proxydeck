import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Copy, Download, RefreshCw, TerminalSquare } from 'lucide-react';
import { api } from '../lib/api';
import type { Service } from '../lib/types';
import { useToast } from './ToastContext';
import { Button, IconButton, Modal } from './ui';

export function LogsModal({ service, onClose }: { service: Service | null; onClose: () => void }) {
  const [follow, setFollow] = useState(true);
  const container = useRef<HTMLDivElement>(null);
  const { push } = useToast();
  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ['logs', service?.id], queryFn: () => api<{ lines: string[] }>(`/services/${service?.id}/logs?tail=500`),
    enabled: !!service, refetchInterval: follow ? 3000 : false,
  });
  useEffect(() => { if (follow && container.current) container.current.scrollTop = container.current.scrollHeight; }, [data, follow]);
  useEffect(() => { setFollow(true); }, [service?.id]);
  const text = data?.lines.join('\n') ?? '';
  const copy = async () => { await navigator.clipboard.writeText(text); push('日志已复制到剪贴板'); };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = `${service?.name ?? 'service'}-${new Date().toISOString().slice(0, 10)}.log`; anchor.click(); URL.revokeObjectURL(url);
  };
  return <Modal open={!!service} onClose={onClose} title={`运行日志 · ${service?.name ?? ''}`} description="合并标准输出与错误输出，最多保留最近 500 行。" wide footer={<><label className="follow-toggle"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />自动跟随最新日志</label><Button variant="secondary" onClick={onClose}>关闭</Button></>}>
    <div className="log-toolbar"><span><TerminalSquare size={16} />PID {service?.pid ?? '—'}</span><div><IconButton label="刷新日志" onClick={() => refetch()}><RefreshCw size={16} className={isFetching ? 'spin' : ''} /></IconButton><IconButton label="复制日志" onClick={copy} disabled={!text}><Copy size={16} /></IconButton><IconButton label="下载日志" onClick={download} disabled={!text}><Download size={16} /></IconButton></div></div>
    <div className="log-viewer" ref={container}>{isLoading ? <div className="log-empty">正在读取日志…</div> : data?.lines.length ? data.lines.map((line, index) => <div className="log-line" key={`${index}-${line.slice(0, 20)}`}><span>{index + 1}</span><code>{line || ' '}</code></div>) : <div className="log-empty">暂无日志。进程启动后，输出会显示在这里。</div>}</div>
  </Modal>;
}
