import { ArrowLeft, Compass } from 'lucide-react';
import { Link } from 'react-router-dom';

export function NotFoundPage() {
  return <div className="not-found"><Compass size={38} /><span>404</span><h1>这个页面不存在</h1><p>导航可能已变更，回到概览继续管理你的服务。</p><Link className="button button-primary" to="/"><ArrowLeft size={16} />返回运行概览</Link></div>;
}
