import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { ToastContext, type ToastItem, type ToastTone } from './ToastContext';

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const remove = useCallback((id: number) => setItems((all) => all.filter((item) => item.id !== id)), []);
  const push = useCallback((message: string, tone: ToastTone = 'success') => {
    const id = Date.now() + Math.random();
    setItems((all) => [...all.slice(-3), { id, message, tone }]);
    window.setTimeout(() => remove(id), tone === 'error' ? 6500 : 4000);
  }, [remove]);
  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {items.map((item) => (
          <div className={`toast toast-${item.tone}`} key={item.id} role="status">
            {item.tone === 'success' ? <CheckCircle2 size={18} /> : item.tone === 'error' ? <XCircle size={18} /> : <Info size={18} />}
            <span>{item.message}</span>
            <button type="button" onClick={() => remove(item.id)} aria-label="关闭通知"><X size={16} /></button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
