import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Radar, Save } from 'lucide-react';
import { api, json } from '../lib/api';
import { formatDate, fromLocalInput, toLocalInput } from '../lib/format';
import type { DiscoveredProcess, Service, ServicePayload, Subscription } from '../lib/types';
import { useToast } from './ToastContext';
import { Button, Field, Modal, Toggle } from './ui';

interface FormState {
  name: string; description: string; mode: 'persistent' | 'temporary'; command: string; args: string;
  workingDir: string; port: string; healthCheck: 'none' | 'tcp' | 'http'; healthTarget: string;
  autoRestart: boolean; maxRetries: string; restartBackoffSeconds: string; subscriptionId: string;
  restartOnSubscription: boolean; expiresAt: string; envText: string;
}

const empty: FormState = {
  name: '', description: '', mode: 'persistent', command: '', args: '', workingDir: '', port: '',
  healthCheck: 'none', healthTarget: '', autoRestart: true, maxRetries: '3', restartBackoffSeconds: '2',
  subscriptionId: '', restartOnSubscription: true, expiresAt: '', envText: '',
};

function parseEnv(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const index = line.indexOf('=');
    if (index < 1) throw new Error(`环境变量“${line}”格式错误，应为 KEY=VALUE。`);
    result[line.slice(0, index).trim()] = line.slice(index + 1);
  }
  return result;
}

export function ServiceForm({ open, service, process, onClose }: { open: boolean; service: Service | null; process?: DiscoveredProcess | null; onClose: () => void }) {
  const [form, setForm] = useState<FormState>(empty);
  const [startAfter, setStartAfter] = useState(true);
  const [clearEnv, setClearEnv] = useState(false);
  const [error, setError] = useState('');
  const { push } = useToast();
  const queryClient = useQueryClient();
  const { data: subscriptions = [] } = useQuery({ queryKey: ['subscriptions'], queryFn: () => api<Subscription[]>('/subscriptions'), enabled: open });

  useEffect(() => {
    if (!open) return;
    setError('');
    setClearEnv(false);
    setStartAfter(!process);
    setForm(process ? {
      ...empty,
      name: `${process.name.replace(/\.[^.]+$/, '')}-${process.ports[0] ?? process.pid}`,
      description: `接管现有进程 PID ${process.pid}；原始监听端口：${process.ports.join('、')}`,
      command: process.executable ?? '', args: process.args.join('\n'), port: process.ports[0]?.toString() ?? '',
      autoRestart: true,
    } : service ? {
      name: service.name, description: service.description, mode: service.mode, command: service.command,
      args: service.args.join('\n'), workingDir: service.workingDir ?? '', port: service.port?.toString() ?? '',
      healthCheck: service.healthCheck, healthTarget: service.healthTarget ?? '', autoRestart: service.autoRestart,
      maxRetries: String(service.maxRetries), restartBackoffSeconds: String(service.restartBackoffSeconds),
      subscriptionId: service.subscriptionId?.toString() ?? '', restartOnSubscription: service.restartOnSubscription,
      expiresAt: toLocalInput(service.expiresAt), envText: '',
    } : empty);
  }, [open, service, process]);

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((old) => ({ ...old, [key]: value }));
  const payload = useMemo((): ServicePayload => ({
    name: form.name.trim(), description: form.description.trim(), mode: form.mode, command: form.command.trim(),
    args: form.args.split('\n').map((item) => item.trim()).filter(Boolean), workingDir: form.workingDir.trim() || null,
    port: form.port ? Number(form.port) : null, healthCheck: form.healthCheck, healthTarget: form.healthTarget.trim() || null,
    autoRestart: form.autoRestart, maxRetries: Number(form.maxRetries), restartBackoffSeconds: Number(form.restartBackoffSeconds),
    subscriptionId: form.subscriptionId ? Number(form.subscriptionId) : null, restartOnSubscription: form.restartOnSubscription,
    expiresAt: fromLocalInput(form.expiresAt), envVars: {},
  }), [form]);

  const mutation = useMutation({
    mutationFn: async (body: ServicePayload) => {
      const requestBody = process ? { ...body, pid: process.pid, processCreateTime: process.createTime } : body;
      const endpoint = process ? '/services/adopt' : service ? `/services/${service.id}` : '/services';
      const saved = await api<Service>(endpoint, json(service && !process ? 'PATCH' : 'POST', requestBody));
      if (!service && !process && startAfter) await api<Service>(`/services/${saved.id}/start`, { method: 'POST' });
      return saved;
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['processes'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['events'] });
      push(process ? `已接管「${saved.name}」，原进程 PID ${saved.pid} 保持运行` : service ? `已保存「${saved.name}」的配置` : startAfter ? `「${saved.name}」已创建并发起启动` : `「${saved.name}」已创建`);
      onClose();
    },
    onError: (reason) => {
      setError(reason instanceof Error ? reason.message : '保存失败');
      queryClient.invalidateQueries({ queryKey: ['services'] });
      queryClient.invalidateQueries({ queryKey: ['processes'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['events'] });
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError('');
    try {
      if (form.mode === 'temporary' && !form.expiresAt) throw new Error('临时实例需要设置到期时间。');
      if (form.mode === 'temporary' && new Date(form.expiresAt).getTime() <= Date.now()) throw new Error('到期时间必须晚于当前时间。');
      if (form.healthCheck === 'http' && !form.healthTarget.trim() && !form.port) throw new Error('HTTP 健康检查需要填写目标 URL 或端口。');
      const body: ServicePayload = { ...payload, envVars: parseEnv(form.envText) };
      const request: Partial<ServicePayload> = { ...body };
      if (service && !form.envText.trim() && !clearEnv) delete request.envVars;
      mutation.mutate(request as ServicePayload);
    } catch (reason) { setError(reason instanceof Error ? reason.message : '请检查表单'); }
  };

  return (
    <Modal open={open} onClose={onClose} title={process ? '接管现有进程' : service ? '编辑服务' : '新建服务'} description={process ? '只登记并监控原进程，本次操作不会启动、停止或重启它。' : '配置真实可执行进程，保存后可随时启停。'} wide footer={<><Button variant="secondary" onClick={onClose}>取消</Button><Button type="submit" form="service-form" loading={mutation.isPending}>{service && !process ? <Save size={16} /> : <Play size={16} />}{process ? '确认接管' : service ? '保存更改' : startAfter ? '创建并启动' : '创建服务'}</Button></>}>
      <form id="service-form" className="service-form" onSubmit={submit}>
        {process && <div className="adoption-banner"><div><Radar size={20} /></div><span><strong>{process.name} · PID {process.pid}</strong><small>启动于 {formatDate(new Date(process.createTime * 1000).toISOString())} · 监听 {process.ports.map((port) => `:${port}`).join('、')}</small></span><i>原进程保持运行</i></div>}
        <section className="form-section"><h3><span>01</span>基本信息</h3><div className="form-grid">
          <Field label="服务名称" required><input value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="例如：Mihomo 主代理" maxLength={100} required /></Field>
          <Field label="运行方式" required><select value={form.mode} onChange={(e) => set('mode', e.target.value as FormState['mode'])} disabled={!!service}><option value="persistent">常驻服务</option><option value="temporary">临时实例</option></select></Field>
          <Field label="描述" className="span-2"><input value={form.description} onChange={(e) => set('description', e.target.value)} placeholder="用途、节点或负责人（选填）" maxLength={1000} /></Field>
          {form.mode === 'temporary' && <Field label="到期时间" required hint="到期后由守护进程自动停止" className="span-2"><input type="datetime-local" value={form.expiresAt} onChange={(e) => set('expiresAt', e.target.value)} required /></Field>}
        </div></section>
        <section className="form-section"><h3><span>02</span>启动配置</h3><div className="form-grid">
          <Field label="可执行文件" required hint={process ? '后端已按 PID 与创建时间重新核验，使用真实路径' : '建议填写绝对路径；启动过程不经过 Shell'} className="span-2"><input value={form.command} onChange={(e) => set('command', e.target.value)} placeholder="例如：C:\Tools\mihomo.exe 或 /usr/local/bin/mihomo" required disabled={!!process} /></Field>
          <Field label="启动参数" hint={process ? '来自原进程真实命令行，仅用于退出后的恢复启动' : '每行一个参数，空行会被忽略'} className="span-2"><textarea value={form.args} onChange={(e) => set('args', e.target.value)} placeholder={'-f\nC:\\Tools\\mihomo\\config.yaml'} rows={3} disabled={!!process} /></Field>
          <Field label="工作目录"><input value={form.workingDir} onChange={(e) => set('workingDir', e.target.value)} placeholder="留空使用管控服务目录" /></Field>
          <Field label="代理端口" hint="用于监听检测与端口冲突预检"><input type="number" min="1" max="65535" value={form.port} onChange={(e) => set('port', e.target.value)} placeholder="7890" /></Field>
        </div></section>
        <section className="form-section"><h3><span>03</span>健康与自愈</h3><div className="form-grid">
          <Field label="健康检查"><select value={form.healthCheck} onChange={(e) => set('healthCheck', e.target.value as FormState['healthCheck'])}><option value="none">仅检查进程是否存活</option><option value="tcp">TCP 端口检查</option><option value="http">HTTP 请求检查</option></select></Field>
          <Field label="检查目标" hint={form.healthCheck === 'tcp' ? '留空检查 127.0.0.1:端口' : 'HTTP 需填写完整 URL 或配置端口'}><input value={form.healthTarget} onChange={(e) => set('healthTarget', e.target.value)} placeholder={form.healthCheck === 'http' ? 'http://127.0.0.1:7890/health' : '127.0.0.1:7890'} disabled={form.healthCheck === 'none'} /></Field>
          <Field label="最大重试次数"><input type="number" min="0" max="100" value={form.maxRetries} onChange={(e) => set('maxRetries', e.target.value)} disabled={!form.autoRestart} /></Field>
          <Field label="重启基础退避（秒）" hint="连续失败时按指数退避"><input type="number" min="0.1" max="3600" step="0.1" value={form.restartBackoffSeconds} onChange={(e) => set('restartBackoffSeconds', e.target.value)} disabled={!form.autoRestart} /></Field>
        </div><Toggle checked={form.autoRestart} onChange={(value) => set('autoRestart', value)} label="异常退出后自动重启" description="手动停止不会被重新拉起；达到最大重试次数后转为失败状态" /></section>
        <section className="form-section"><h3><span>04</span>订阅联动</h3><div className="form-grid"><Field label="关联订阅" className="span-2"><select value={form.subscriptionId} onChange={(e) => set('subscriptionId', e.target.value)}><option value="">不关联订阅</option>{subscriptions.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.outputPath}</option>)}</select></Field></div><Toggle checked={form.restartOnSubscription} onChange={(value) => set('restartOnSubscription', value)} label="订阅内容变化后重启" description="仅内容哈希实际变化时生效，避免无意义重启" disabled={!form.subscriptionId} /></section>
        <details className="advanced-section"><summary>高级环境变量{service?.envKeys.length ? `（已有 ${service.envKeys.length} 项）` : ''}</summary><Field label="环境变量" hint="每行 KEY=VALUE。值仅写入，不会通过接口回显或写入审计日志。"><textarea value={form.envText} onChange={(e) => { set('envText', e.target.value); setClearEnv(false); }} placeholder={'HTTP_PROXY=http://127.0.0.1:7890\nNO_PROXY=localhost,127.0.0.1'} rows={3} /></Field>{service && service.envKeys.length > 0 && <div className="existing-env"><span>现有键：{service.envKeys.join('、')}</span><label><input type="checkbox" checked={clearEnv} onChange={(e) => { setClearEnv(e.target.checked); if (e.target.checked) set('envText', ''); }} />清空现有环境变量</label></div>}</details>
        {!service && !process && <Toggle checked={startAfter} onChange={setStartAfter} label="创建后立即启动" description="若启动失败，服务配置仍会保留，可查看日志排查" />}
        {error && <div className="form-error" role="alert">{error}</div>}
      </form>
    </Modal>
  );
}
