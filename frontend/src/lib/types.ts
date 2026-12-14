export type ServiceStatus = 'stopped' | 'starting' | 'running' | 'degraded' | 'stopping' | 'restarting' | 'failed';
export type ServiceMode = 'persistent' | 'temporary';
export type HealthCheck = 'none' | 'tcp' | 'http';

export interface Service {
  id: number;
  name: string;
  description: string;
  mode: ServiceMode;
  command: string;
  args: string[];
  workingDir: string | null;
  port: number | null;
  healthCheck: HealthCheck;
  healthTarget: string | null;
  autoRestart: boolean;
  maxRetries: number;
  restartBackoffSeconds: number;
  subscriptionId: number | null;
  restartOnSubscription: boolean;
  expiresAt: string | null;
  envKeys: string[];
  enabledDesired: boolean;
  status: ServiceStatus;
  pid: number | null;
  startedAt: string | null;
  lastExitCode: number | null;
  lastError: string | null;
  restartCount: number;
  cpuPercent: number;
  memoryBytes: number;
  listening: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface ServicePayload {
  name: string;
  description: string;
  mode: ServiceMode;
  command: string;
  args: string[];
  workingDir?: string | null;
  port?: number | null;
  healthCheck: HealthCheck;
  healthTarget?: string | null;
  autoRestart: boolean;
  maxRetries: number;
  restartBackoffSeconds: number;
  subscriptionId?: number | null;
  restartOnSubscription: boolean;
  expiresAt?: string | null;
  envVars: Record<string, string>;
}

export interface DiscoveredProcess {
  pid: number;
  name: string;
  executable: string | null;
  args: string[];
  createTime: number;
  ports: number[];
  processStatus: string;
  kind: 'proxy' | 'system' | 'other';
  managed: boolean;
  serviceId: number | null;
  adoptable: boolean;
  reason: string | null;
  cpuPercent: number;
  memoryBytes: number;
}

export interface ProxySubscription {
  id: number;
  name: string;
  kind: 'local_v2rayn' | 'local_clash' | 'url';
  maskedLocation: string;
  autoRefresh: boolean;
  refreshIntervalSeconds: number;
  enabled: boolean;
  lastRefreshAt: string | null;
  nextRefreshAt: string | null;
  lastStatus: 'idle' | 'success' | 'error';
  lastError: string | null;
  nodeCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface ProxyNode {
  id: number;
  subscriptionId: number;
  subscriptionName: string;
  nodeKey: string;
  remark: string;
  protocol: string;
  addressMasked: string;
  port: number;
  network: string;
  tls: string;
  tags: string[];
  multiplier: number | null;
  enabled: boolean;
  serviceId: number | null;
  serviceStatus: string | null;
  servicePort: number | null;
  createdAt: string;
  updatedAt: string;
}

export interface LocalSourceCandidate {
  name: string;
  kind: 'local_v2rayn' | 'local_clash' | 'url';
  location: string;
  exists: boolean;
}

export interface Subscription {
  id: number;
  name: string;
  maskedUrl: string;
  outputPath: string;
  intervalSeconds: number;
  autoRefresh: boolean;
  lastRefreshAt: string | null;
  nextRefreshAt: string | null;
  lastStatus: 'idle' | 'success' | 'error';
  lastError: string | null;
  contentHash: string | null;
  contentSize: number;
  createdAt: string;
  updatedAt: string;
}

export interface SubscriptionPayload {
  name: string;
  url?: string;
  outputPath: string;
  intervalSeconds: number;
  autoRefresh: boolean;
}

export interface Overview {
  host: {
    hostname: string;
    platform: string;
    cpuPercent: number;
    memoryPercent: number;
    memoryUsed: number;
    memoryTotal: number;
    uptimeSeconds: number;
  };
  stats: {
    total: number;
    running: number;
    degraded: number;
    stopped: number;
    listeningPorts: number;
    subscriptions: number;
    discoveredProcesses: number;
    discoveredPorts: number;
    unmanagedProcesses: number;
    proxyProcesses: number;
    unmanagedProxyProcesses: number;
    adoptableProxyProcesses: number;
    proxySubscriptions: number;
    proxyNodes: number;
    nodeServices: number;
    discoveryError: string | null;
  };
  history: Array<{ timestamp: string; cpuPercent: number; memoryPercent: number; running: number }>;
}

export interface AuditEvent {
  id: number;
  type: string;
  message: string;
  severity: 'info' | 'success' | 'warning' | 'error';
  serviceId: number | null;
  createdAt: string;
}
