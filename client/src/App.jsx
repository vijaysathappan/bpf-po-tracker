import React, { useEffect, useState } from 'react';
import { apiRequest, getStoredToken, setStoredToken } from './api/client.js';
import { LoginScreen } from './components/LoginScreen.jsx';
import { AppShell } from './components/AppShell.jsx';
import { OverviewHome } from './components/OverviewHome.jsx';
import { DashboardHub } from './components/DashboardHub.jsx';
import { PurchaseOrders } from './components/PurchaseOrders.jsx';
import { LifecycleBoard } from './components/LifecycleBoard.jsx';
import { InvoicesBoard } from './components/InvoicesBoard.jsx';
import { DispatchDirectory } from './components/DispatchDirectory.jsx';
import { VendorsClients } from './components/VendorsClients.jsx';
import { UsersAdmin } from './components/UsersAdmin.jsx';
import { AuditTrail } from './components/AuditTrail.jsx';
import { AiUsageMetrics } from './components/AiUsageMetrics.jsx';

export function App() {
  const [user, setUser] = useState(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [activeTab, setActiveTab] = useState('overview');

  useEffect(() => {
    const onUnauthorized = () => {
      setStoredToken('');
      setUser(null);
    };
    window.addEventListener('bpf-unauthorized', onUnauthorized);

    const token = getStoredToken();
    if (!token) {
      setCheckingSession(false);
      return () => window.removeEventListener('bpf-unauthorized', onUnauthorized);
    }
    apiRequest('/api/auth/me')
      .then((res) => setUser(res.user))
      .catch(() => setStoredToken(''))
      .finally(() => setCheckingSession(false));

    return () => window.removeEventListener('bpf-unauthorized', onUnauthorized);
  }, []);

  function handleAuthenticated(token, authedUser) {
    setStoredToken(token);
    setUser(authedUser);
    setActiveTab('overview');
  }

  async function handleLogout() {
    try {
      await apiRequest('/api/auth/logout', { method: 'POST' });
    } catch {
      // ignore network error on logout
    }
    setStoredToken('');
    setUser(null);
  }

  if (checkingSession) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', color: 'var(--text-muted)' }}>
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return <LoginScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <AppShell user={user} activeTab={activeTab} onTabChange={setActiveTab} onLogout={handleLogout}>
      {activeTab === 'overview' && <OverviewHome user={user} onNavigate={setActiveTab} />}
      {activeTab === 'dashboard' && <DashboardHub user={user} />}
      {activeTab === 'pos' && <PurchaseOrders user={user} />}
      {activeTab === 'lifecycle' && <LifecycleBoard user={user} />}
      {activeTab === 'invoices' && ['admin', 'accounts', 'management'].includes(user.role) && <InvoicesBoard user={user} />}
      {activeTab === 'dispatch' && <DispatchDirectory user={user} />}
      {activeTab === 'partners' && <VendorsClients user={user} />}
      {activeTab === 'audit' && ['admin', 'accounts', 'management'].includes(user.role) && <AuditTrail />}
      {activeTab === 'ai-usage' && ['admin', 'super_admin'].includes(user.role) && <AiUsageMetrics />}
      {activeTab === 'users' && ['admin', 'super_admin'].includes(user.role) && <UsersAdmin currentUser={user} />}
    </AppShell>
  );
}

export default App;
