import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { LoaderCircle } from 'lucide-react';
import { AuthProvider } from './components/AuthProvider';
import { useAuth } from './components/AuthContext';
import { AppShell } from './components/AppShell';
import { ToastProvider } from './components/ToastProvider';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';
import { ServicesPage } from './pages/ServicesPage';
import { SubscriptionsPage } from './pages/SubscriptionsPage';
import { ProxyNodesPage } from './pages/ProxyNodesPage';
import { EventsPage } from './pages/EventsPage';
import { SettingsPage } from './pages/SettingsPage';
import { NotFoundPage } from './pages/NotFoundPage';

function ProtectedApp() {
  const { username, loading } = useAuth();
  if (loading) return <div className="app-loading"><div className="brand-mark"><LoaderCircle className="spin" /></div><strong>ProxyDeck</strong><span>正在建立安全会话…</span></div>;
  if (!username) return <Navigate to="/login" replace />;
  return <AppShell />;
}

export default function App() {
  return <BrowserRouter><ToastProvider><AuthProvider><Routes><Route path="/login" element={<LoginPage />} /><Route element={<ProtectedApp />}><Route index element={<OverviewPage />} /><Route path="services" element={<ServicesPage />} /><Route path="subscriptions" element={<SubscriptionsPage />} /><Route path="node-library" element={<ProxyNodesPage />} /><Route path="events" element={<EventsPage />} /><Route path="settings" element={<SettingsPage />} /><Route path="*" element={<NotFoundPage />} /></Route></Routes></AuthProvider></ToastProvider></BrowserRouter>;
}
