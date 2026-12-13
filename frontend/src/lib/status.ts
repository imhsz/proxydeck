import type { ServiceStatus } from './types';

export const statusMeta: Record<ServiceStatus, { label: string; tone: string }> = {
  running: { label: '运行中', tone: 'success' },
  degraded: { label: '健康异常', tone: 'warning' },
  stopped: { label: '已停止', tone: 'neutral' },
  starting: { label: '启动中', tone: 'info' },
  stopping: { label: '停止中', tone: 'neutral' },
  restarting: { label: '重启中', tone: 'info' },
  failed: { label: '运行失败', tone: 'danger' },
};

export const eventTypeLabels: Record<string, string> = {
  service_created: '创建服务',
  service_updated: '更新配置',
  service_deleted: '删除服务',
  service_started: '启动服务',
  service_stopped: '停止服务',
  service_restarted: '重启服务',
  process_exited: '进程退出',
  process_restart: '自愈重启',
  health_failed: '健康异常',
  subscription_created: '创建订阅',
  subscription_updated: '更新订阅',
  subscription_deleted: '删除订阅',
  subscription_refreshed: '刷新订阅',
  subscription_failed: '订阅失败',
};
