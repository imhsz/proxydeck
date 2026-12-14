import { Clock3, FileTerminal, Link2, Pencil, Play, RotateCw, Square, Trash2 } from 'lucide-react';
import type { Service } from '../lib/types';
import { formatBytes, formatDate, relativeTime } from '../lib/format';
import { EmptyState, IconButton, StatusBadge } from './ui';
import { Boxes, Plus } from 'lucide-react';

interface Props {
  services: Service[];
  busy: string;
  onAction: (service: Service, action: 'start' | 'stop' | 'restart') => void;
  onEdit: (service: Service) => void;
  onDelete: (service: Service) => void;
  onRebind: (service: Service) => void;
  onLogs: (service: Service) => void;
  onCreate: () => void;
}

export function ServiceTable({ services, busy, onAction, onEdit, onDelete, onRebind, onLogs, onCreate }: Props) {
  if (!services.length) return <EmptyState icon={<Boxes size={26} />} title="还没有符合条件的服务" description="新建一个常驻代理或临时实例，真实运行状态会显示在这里。" action={<button className="button button-primary" onClick={onCreate}><Plus size={16} />新建服务</button>} />;
  return (
    <div className="table-wrap"><table className="data-table service-table"><thead><tr><th>服务</th><th>状态</th><th>端口</th><th>资源占用</th><th>运行信息</th><th><span className="sr-only">操作</span></th></tr></thead><tbody>
      {services.map((service) => {
        const active = ['running', 'degraded'].includes(service.status);
        const transitional = ['starting', 'stopping', 'restarting'].includes(service.status);
        return <tr key={service.id}>
          <td><div className="service-name-cell"><div className={`service-avatar ${active ? 'active' : ''}`}>{service.name.slice(0, 1).toUpperCase()}</div><div><div className="service-title"><strong>{service.name}</strong><span className={`mode-tag ${service.mode}`}>{service.mode === 'persistent' ? '常驻' : '临时'}</span></div><span className="command-text" title={[service.command, ...service.args].join(' ')}>{service.command}</span>{service.lastError && <span className="inline-error" title={service.lastError}>{service.lastError}</span>}</div></div></td>
          <td><StatusBadge status={service.status} />{service.autoRestart && <span className="sub-status">自愈已开启</span>}</td>
          <td>{service.port ? <div className="port-cell"><strong>:{service.port}</strong><span><i className={service.listening ? 'listening' : ''} />{service.listening ? '正在监听' : '未监听'}</span></div> : <span className="muted">未配置</span>}</td>
          <td><div className="resource-cell"><span>CPU <strong>{service.cpuPercent.toFixed(1)}%</strong></span><span>内存 <strong>{formatBytes(service.memoryBytes)}</strong></span></div></td>
          <td><div className="runtime-cell"><span>PID {service.pid ?? '—'} · 重启 {service.restartCount} 次</span><small>{service.mode === 'temporary' && service.expiresAt ? <><Clock3 size={12} />{relativeTime(service.expiresAt)}到期</> : service.startedAt ? `启动于 ${formatDate(service.startedAt)}` : `更新于 ${formatDate(service.updatedAt)}`}</small></div></td>
          <td><div className="row-actions">
            {active ? <IconButton label="停止" disabled={!!busy || transitional} onClick={() => onAction(service, 'stop')}><Square size={16} /></IconButton> : <IconButton label="启动" className="action-play" disabled={!!busy || transitional} onClick={() => onAction(service, 'start')}><Play size={16} /></IconButton>}
            <IconButton label="重启" disabled={!!busy || transitional} onClick={() => onAction(service, 'restart')}><RotateCw size={16} className={busy === `${service.id}:restart` ? 'spin' : ''} /></IconButton>
            {!active && service.port && <IconButton label="重绑现有进程" disabled={!!busy || transitional} onClick={() => onRebind(service)}><Link2 size={16} /></IconButton>}
            <IconButton label="运行日志" onClick={() => onLogs(service)}><FileTerminal size={16} /></IconButton>
            <IconButton label="编辑配置" onClick={() => onEdit(service)}><Pencil size={16} /></IconButton>
            <IconButton label="删除服务" className="action-delete" disabled={!!busy} onClick={() => onDelete(service)}><Trash2 size={16} /></IconButton>
          </div></td>
        </tr>;
      })}
    </tbody></table></div>
  );
}
