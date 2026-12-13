import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, json } from '../lib/api';
import { AuthContext } from './AuthContext';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [username, setUsername] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    api<{ username: string }>('/auth/me')
      .then((user) => { if (active) setUsername(user.username); })
      .catch(() => { if (active) setUsername(null); })
      .finally(() => { if (active) setLoading(false); });
    const expired = () => setUsername(null);
    window.addEventListener('proxydeck:unauthorized', expired);
    return () => {
      active = false;
      window.removeEventListener('proxydeck:unauthorized', expired);
    };
  }, []);

  const login = useCallback(async (name: string, password: string) => {
    const user = await api<{ username: string }>('/auth/login', json('POST', { username: name, password }));
    setUsername(user.username);
  }, []);

  const logout = useCallback(async () => {
    try { await api('/auth/logout', { method: 'POST' }); } finally { setUsername(null); }
  }, []);

  const value = useMemo(() => ({ username, loading, login, logout }), [username, loading, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
