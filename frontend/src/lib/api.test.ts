import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError, json } from './api';

afterEach(() => vi.unstubAllGlobals());

describe('API client', () => {
  it('adds JSON and CSRF headers for mutations', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    await expect(api<{ ok: boolean }>('/services', json('POST', { name: 'test' }))).resolves.toEqual({ ok: true });
    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = new Headers(options.headers);
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(headers.get('X-Requested-With')).toBe('XMLHttpRequest');
    expect(options.credentials).toBe('same-origin');
  });

  it('returns a useful server error without inventing data', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: '端口已被占用' }), { status: 409 })));
    const request = api('/services/1/start', { method: 'POST' });
    await expect(request).rejects.toMatchObject({ message: '端口已被占用', status: 409 } satisfies Partial<ApiError>);
  });

  it('handles a 204 response and network failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    await expect(api<void>('/services/1', { method: 'DELETE' })).resolves.toBeUndefined();
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
    await expect(api('/overview')).rejects.toThrow('无法连接管控服务');
  });
});
