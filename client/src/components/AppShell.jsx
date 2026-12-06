import React, { useEffect, useState } from 'react';
import {
  LayoutDashboard,
  BarChart3,
  ClipboardList,
  GitBranch,
  Receipt,
  Truck,
  Building2,
  Users,
  History,
  LogOut,
  Menu,
  X,
  EyeOff,
  Eye,
  ChevronLeft,
  ChevronRight,
  Activity,
  Cpu,
} from 'lucide-react';
import { apiRequest } from '../api/client.js';

export function AppShell({ user, activeTab, onTabChange, onLogout, children }) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [pulse, setPulse] = useState(null);

  useEffect(() => {
    let active = true;
    apiRequest('/api/dispatch/overview')
      .then((res) => {
        if (active) setPulse(res.counts || null);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [activeTab]);

  const opsItems = [
    { id: 'overview', label: 'Operations Hub', shortLabel: 'Home', icon: LayoutDashboard, visible: true },
    {
      id: 'dashboard',
      label: 'Analytics & SLA',
      shortLabel: 'Analytics',
      icon: BarChart3,
      badge: pulse?.overdueHolds > 0 ? `${pulse.overdueHolds} SLA` : null,
      badgeWarn: (pulse?.overdueHolds || 0) > 0,
      visible: true,
    },
    {
      id: 'pos',
      label: 'Purchase Orders',
      shortLabel: 'POs',
      icon: ClipboardList,
      badge: pulse?.pos ? String(pulse.pos) : null,
      visible: true,
    },
    {
      id: 'lifecycle',
      label: 'Store Rollout',
      shortLabel: 'Rollout',
      icon: GitBranch,
      badge: pulse?.onHoldStores > 0 ? `${pulse.onHoldStores} hold` : null,
      badgeWarn: (pulse?.onHoldStores || 0) > 0,
      visible: true,
    },
    {
      id: 'dispatch',
      label: 'Courier & Stores',
      shortLabel: 'Dispatch',
      icon: Truck,
      badge: pulse?.inTransit > 0 ? `${pulse.inTransit} transit` : null,
      visible: true,
    },
  ].filter((item) => item.visible);

  const financeAuditItems = [
    {
      id: 'invoices',
      label: 'Billing & Zoho Sync',
      shortLabel: 'Billing',
      icon: Receipt,
      badge: pulse?.unmatchedInvoices > 0 ? `${pulse.unmatchedInvoices} queue` : pulse?.readyToInvoice > 0 ? `${pulse.readyToInvoice} ready` : null,
      badgeWarn: (pulse?.unmatchedInvoices || 0) > 0,
      visible: ['admin', 'accounts', 'management'].includes(user.role),
    },
    {
      id: 'partners',
      label: 'Clients & Vendors',
      shortLabel: 'Partners',
      icon: Building2,
      visible: true,
    },
    {
      id: 'audit',
      label: 'Activity Ledger',
      shortLabel: 'Activity',
      icon: History,
      visible: ['admin', 'accounts', 'management'].includes(user.role),
    },
  ].filter((item) => item.visible);

  const adminItems = [
    {
      id: 'ai-usage',
      label: 'AI OCR & Tokens',
      shortLabel: 'AI Usage',
      icon: Cpu,
      visible: user.role === 'admin' || user.role === 'super_admin',
    },
    {
      id: 'users',
      label: 'Team & Permissions',
      shortLabel: 'Team',
      icon: Users,
      visible: user.role === 'admin' || user.role === 'super_admin',
    },
  ].filter((item) => item.visible);

  const allNav = [...opsItems, ...financeAuditItems, ...adminItems];
  const activeMeta = allNav.find((n) => n.id === activeTab) || allNav[0];
  const initials = user.fullName
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const liveRatio = pulse?.stores ? Math.min(100, Math.round(((pulse.liveStores || 0) / Math.max(pulse.stores, 1)) * 100)) : 0;

  function handleSelect(id) {
    onTabChange(id);
    setDrawerOpen(false);
  }

  function renderNavGroup(title, items) {
    if (!items.length) return null;
    return (
      <>
        <div className="nav-section-label">{title}</div>
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              title={collapsed ? item.label : undefined}
              className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => handleSelect(item.id)}
            >
              <Icon size={18} />
              <span className="nav-item-label">{item.label}</span>
              {item.badge && (
                <span className={`nav-item-badge ${item.badgeWarn ? 'warn' : ''}`}>{item.badge}</span>
              )}
            </button>
          );
        })}
      </>
    );
  }

  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <div className={`drawer-overlay ${drawerOpen ? 'open' : ''}`} onClick={() => setDrawerOpen(false)} />

      <aside className={`sidebar ${drawerOpen ? 'open' : ''}`}>
        <div className="sidebar-brand">
          <div className="brand-mark">
            <img src="/bpf-logo.png" alt="Bipolar Factory logo" />
          </div>
          <div className="brand-text" style={{ flex: 1 }}>
            <h1>Bipolar Factory</h1>
            <span>Order to Cash Cloud</span>
          </div>
          <button
            type="button"
            className="menu-toggle"
            style={{ background: 'transparent', borderColor: 'rgba(255,255,255,0.18)', color: '#fff' }}
            onClick={() => setDrawerOpen(false)}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Primary Navigation">
          {renderNavGroup('Operations', opsItems)}
          {renderNavGroup('Billing & Network', financeAuditItems)}
          {renderNavGroup('Administration', adminItems)}
        </nav>

        {pulse && (
          <div className="sidebar-pulse-card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 11, color: '#bae6fd', marginBottom: 6 }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 600 }}>
                <Activity size={12} /> Fleet Live Rate
              </span>
              <strong className="mono" style={{ color: '#fff' }}>{liveRatio}%</strong>
            </div>
            <div className="progress-track" style={{ background: 'rgba(255,255,255,0.14)', height: 6 }}>
              <div
                className="progress-fill"
                style={{
                  width: `${liveRatio}%`,
                  background: 'linear-gradient(90deg, #38bdf8 0%, #2dd4bf 100%)',
                }}
              />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10.5, color: '#93c5fd', marginTop: 6 }}>
              <span>{pulse.liveStores ?? 0} live</span>
              <span>{pulse.invoicedStores ?? 0} billed</span>
            </div>
          </div>
        )}

        <div className="sidebar-footer">
          <div className="user-pill">
            <div className="user-avatar">{initials}</div>
            <div className="user-meta">
              <strong>{user.fullName}</strong>
              <span>{user.role}</span>
            </div>
            <button
              type="button"
              onClick={onLogout}
              title="Sign out"
              style={{
                background: 'rgba(255,255,255,0.1)',
                border: '1px solid rgba(186,230,253,0.18)',
                color: '#e0f2fe',
                width: 32,
                height: 32,
                borderRadius: 9,
                cursor: 'pointer',
                display: 'grid',
                placeItems: 'center',
                transition: 'background 0.2s ease',
              }}
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="menu-toggle"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={18} />
            </button>
            <h2 className="topbar-title">{activeMeta.label}</h2>
          </div>

          <div className="topbar-right">
            <span className={`badge ${user.canSeeFinancials ? 'badge-emerald' : 'badge-sky'}`}>
              {user.canSeeFinancials ? <Eye size={13} /> : <EyeOff size={13} />}
              {user.canSeeFinancials ? 'Financial Clearance' : 'Operations View'}
            </span>
            <span className="badge badge-indigo" style={{ textTransform: 'capitalize' }}>
              {user.role}
            </span>
          </div>
        </header>

        <main className="page-content">
          <div key={activeTab} className="view-slide-in">
            {children}
          </div>
        </main>
      </div>

      <nav className="mobile-bottom-nav" aria-label="Mobile Navigation">
        {allNav.slice(0, 4).map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              className={`mobile-nav-btn ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => handleSelect(item.id)}
            >
              <Icon size={18} />
              <span>{item.shortLabel}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
