import { AlertCircle, RefreshCw } from 'lucide-react';
import { Button } from './ui';

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div className="error-state"><AlertCircle size={28} /><div><strong>数据暂时不可用</strong><p>{message}</p></div><Button variant="secondary" onClick={onRetry}><RefreshCw size={15} />重试</Button></div>;
}
