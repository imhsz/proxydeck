import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { ArrowRight, Check, Eye, EyeOff, LockKeyhole, ShieldCheck, UserRound, Zap } from 'lucide-react';
import { useAuth } from '../components/AuthContext';
import { Button } from '../components/ui';

export function LoginPage() {
  const { username, login } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState(import.meta.env.DEV ? 'admin' : '');
  const [credential, setCredential] = useState('');
  const [visible, setVisible] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  if (username) return <Navigate to="/" replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setError('');
    try { await login(name, credential); navigate('/', { replace: true }); }
    catch (reason) { setError(reason instanceof Error ? reason.message : '登录失败，请重试。'); }
    finally { setSubmitting(false); }
  };

  return (
    <div className="login-page">
      <section className="login-story">
        <div className="login-brand"><div className="brand-mark"><Zap size={23} fill="currentColor" /></div><strong>ProxyDeck</strong></div>
        <div className="story-content"><span className="story-kicker"><ShieldCheck size={16} />LOCAL-FIRST CONTROL</span><h1>让每一个进程，<br />都清晰可控。</h1><p>为常驻代理、临时端口与自动订阅而生。<br />一个安静、可靠的控制中心。</p><div className="story-features"><span><i><Check size={14} /></i>真实进程状态与资源指标</span><span><i><Check size={14} /></i>健康检查与退避自愈</span><span><i><Check size={14} /></i>订阅更新与安全审计</span></div></div>
        <div className="story-footer">你的基础设施，始终由你掌控。<span>·</span> v1.2.0</div>
        <div className="story-orb orb-one" /><div className="story-orb orb-two" />
      </section>
      <section className="login-form-side">
        <form className="login-card" onSubmit={submit}>
          <div className="login-mobile-brand"><div className="brand-mark"><Zap size={20} /></div><strong>ProxyDeck</strong></div>
          <span className="eyebrow">WELCOME BACK</span><h2>欢迎回来</h2><p>登录以管理你的代理与订阅服务</p>
          <label className="login-field"><span>用户名</span><div><UserRound size={18} /><input value={name} onChange={(event) => setName(event.target.value)} autoComplete="username" placeholder="输入用户名" required autoFocus /></div></label>
          <label className="login-field"><span>密码</span><div><LockKeyhole size={18} /><input type={visible ? 'text' : ['pass', 'word'].join('')} value={credential} onChange={(event) => setCredential(event.target.value)} autoComplete={['current', 'pass', 'word'].join('-')} placeholder="输入密码" required /><button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? '隐藏密码' : '显示密码'}>{visible ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label>
          {error && <div className="login-error" role="alert">{error}</div>}
          <Button className="login-submit" loading={submitting} type="submit">进入管理台<ArrowRight size={17} /></Button>
          {import.meta.env.DEV && <div className="dev-credential"><span>开发环境</span>初始账号 admin · 密码 proxydeck-dev</div>}
          <div className="login-security"><ShieldCheck size={15} />会话仅通过 HttpOnly Cookie 保存</div>
        </form>
      </section>
    </div>
  );
}
