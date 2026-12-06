import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Truck,
  Store,
  AlertTriangle,
  Building2,
  Wrench,
  ArrowUpRight,
  ShieldCheck,
  Clock,
  Receipt,
  ClipboardList,
  ChevronRight,
  X,
  PauseCircle,
} from 'lucide-react';
import { apiRequest } from '../api/client.js';
import { StoreTimelineView } from './StoreTimelineView.jsx';

export function OverviewHome({ user, onNavigate }) {
  const [overview, setOverview] = useState(null);
  const [dash, setDash] = useState(null);
  const [error, setError] = useState('');
  const [drawerQueue, setDrawerQueue] = useState(null); // { title, items }
  const [selectedStoreId, setSelectedStoreId] = useState(null);

  function loadCommandCenter() {
    Promise.all([
      apiRequest('/api/dispatch/overview'),
      apiRequest('/api/dashboard'),
    ])
      .then(([ov, d]) => {
        setOverview(ov);
        setDash(d);
      })
      .catch((err) => setError(err.message));
  }

  useEffect(() => {
    loadCommandCenter();
  }, []);

  if (selectedStoreId) {
    return (
      <StoreTimelineView
        poStoreId={selectedStoreId}
        user={user}
        onBack={() => {
          setSelectedStoreId(null);
          loadCommandCenter();
        }}
      />
    );
  }

  const counts = overview?.counts || {};
  const actionLists = dash?.actionLists || {};
  const queues = [
    {
      key: 'deliveredNotInstalled',
      title: 'Delivered · Awaiting Installation',
      subtitle: 'Hardware reached site — schedule vendor or engineer visit',
      items: actionLists.deliveredNotInstalled || [],
      tone: 'badge-amber',
    },
    {
      key: 'installedWithoutSignedReport',
      title: 'Installed · Pending Sign-Off Report',
      subtitle: 'Upload manager signed sheet to unlock billing eligibility',
      items: actionLists.installedWithoutSignedReport || [],
      tone: 'badge-indigo',
    },
    {
      key: 'liveNotInvoiced',
      title: 'Live · Ready to Invoice',
      subtitle: 'Signed report & welcome handover verified — ready in Zoho Books',
      items: actionLists.liveNotInvoiced || [],
      tone: 'badge-emerald',
    },
    {
      key: 'submittedNotApproved',
      title: 'Submitted · Awaiting Client Approval',
      subtitle: 'Follow up with client billing desk for invoice sign-off',
      items: actionLists.submittedNotApproved || [],
      tone: 'badge-sky',
    },
    {
      key: 'approvedNotPaid',
      title: 'Approved · Awaiting Settlement',
      subtitle: 'Approved invoices pending NEFT/RTGS credit confirmation',
      items: actionLists.approvedNotPaid || [],
      tone: 'badge-indigo',
    },
    {
      key: 'overdueHolds',
      title: 'Overdue Holds Requiring Follow-Up',
      subtitle: 'Expected resume date has passed — confirm site readiness',
      items: actionLists.overdueHolds || [],
      tone: 'badge-rose',
    },
  ];

  const stages = dash?.pipeline?.stages || [];
  const totalTracked = dash?.totalPoStores || 0;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
            <span className="badge" style={{ background: 'rgba(56, 189, 248, 0.25)', color: '#e0f2fe', borderColor: 'rgba(186,230,253,0.3)' }}>
              Operations Command Center
            </span>
            <span className="badge" style={{ background: 'rgba(20, 184, 166, 0.28)', color: '#ccfbf1', borderColor: 'rgba(153,246,228,0.3)' }}>
              <ShieldCheck size={13} /> {counts.pos ?? 0} Active PO(s)
            </span>
          </div>
          <h2>Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 17 ? 'afternoon' : 'evening'}, {user.fullName}</h2>
          <p>
            Track day-to-day store installations, clear billing bottlenecks, monitor courier transit, and settle open purchase orders cleanly.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate('dashboard')}>
            Analytics &amp; SLA
            <ArrowUpRight size={15} />
          </button>
          <button
            type="button"
            className="btn"
            style={{ background: 'rgba(255,255,255,0.14)', color: '#fff', borderColor: 'rgba(255,255,255,0.28)' }}
            onClick={() => onNavigate('pos')}
          >
            Purchase Orders
          </button>
        </div>
      </section>

      {error && <div className="alert-box alert-error">{error}</div>}

      <section className="kpi-grid" style={{ marginBottom: 0 }}>
        <div className="kpi-card">
          <div>
            <div className="kpi-label">Registered Stores</div>
            <div className="kpi-value">{counts.stores ?? '—'}</div>
            <div className="kpi-foot">{counts.liveStores ?? 0} live · {counts.onHoldStores ?? 0} on hold</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(224,242,254,0.9)', color: '#0284c7' }}>
            <Store size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">Hardware Shipments</div>
            <div className="kpi-value">{counts.shipments ?? '—'}</div>
            <div className="kpi-foot">{counts.delivered ?? 0} delivered · {counts.inTransit ?? 0} in transit</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(204,251,241,0.9)', color: '#0d9488' }}>
            <Truck size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">Faulty / Replacement</div>
            <div className="kpi-value">{counts.faultyOrRto ?? '—'}</div>
            <div className="kpi-foot">Active hardware exception watch</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(255,228,230,0.9)', color: '#e11d48' }}>
            <AlertTriangle size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">Clients &amp; Vendors</div>
            <div className="kpi-value">
              {counts.clients ?? '—'} / {counts.vendors ?? '—'}
            </div>
            <div className="kpi-foot">{counts.readyToInvoice ?? 0} store(s) ready to bill</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(254,243,199,0.9)', color: '#d97706' }}>
            <Wrench size={20} />
          </div>
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Today&rsquo;s Operational Queues</h3>
              <p className="card-subtitle">Select any queue to inspect waiting stores in the slide-over drawer</p>
            </div>
          </div>
          <div className="card-padded" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {queues.map((q) => (
              <button
                key={q.key}
                type="button"
                onClick={() => setDrawerQueue(q)}
                style={{
                  width: '100%',
                  textAlign: 'left',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: '12px 14px',
                  borderRadius: 12,
                  border: '1px solid var(--border-light)',
                  background: 'rgba(255, 255, 255, 0.62)',
                  cursor: 'pointer',
                  transition: 'all 0.2s cubic-bezier(0.22, 1, 0.36, 1)',
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 13.5, fontWeight: 700, color: 'var(--text-primary)' }}>{q.title}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>{q.subtitle}</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                  <span className={`badge ${q.items.length > 0 ? q.tone : 'badge-slate'} mono`}>
                    {q.items.length}
                  </span>
                  <ChevronRight size={15} style={{ color: 'var(--text-muted)' }} />
                </div>
              </button>
            ))}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Rollout Funnel &amp; Quick Shortcuts</h3>
              <p className="card-subtitle">Live progress across all 11 Order-to-Cash milestones</p>
            </div>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 16 }}>
            <div style={{ display: 'grid', gap: 9 }}>
              {[
                { label: 'Pre-Dispatch & In Transit (Stages 1–2)', total: stages.filter((s) => s.stage <= 2).reduce((a, b) => a + b.total, 0), color: '#0ea5e9' },
                { label: 'Site Delivery & Install (Stages 3–6)', total: stages.filter((s) => s.stage >= 3 && s.stage <= 6).reduce((a, b) => a + b.total, 0), color: '#0284c7' },
                { label: 'Live & Billing Queue (Stages 7–9)', total: stages.filter((s) => s.stage >= 7 && s.stage <= 9).reduce((a, b) => a + b.total, 0), color: '#0d9488' },
                { label: 'Approved & Settled (Stages 10–11)', total: stages.filter((s) => s.stage >= 10).reduce((a, b) => a + b.total, 0), color: '#059669' },
              ].map((band) => {
                const pct = totalTracked ? Math.round((band.total / totalTracked) * 100) : 0;
                return (
                  <div key={band.label} style={{ display: 'grid', gap: 4 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5 }}>
                      <span style={{ fontWeight: 600 }}>{band.label}</span>
                      <span className="mono" style={{ fontWeight: 700 }}>{band.total} ({pct}%)</span>
                    </div>
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${pct}%`, background: band.color }} />
                    </div>
                  </div>
                );
              })}
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10 }}>
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate('pos')}>
                <ClipboardList size={15} /> Open POs
              </button>
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate('lifecycle')}>
                <Clock size={15} /> Store Rollout
              </button>
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate('dispatch')}>
                <Truck size={15} /> Courier Dispatch
              </button>
              {['admin', 'accounts', 'management'].includes(user.role) ? (
                <button type="button" className="btn btn-secondary" onClick={() => onNavigate('invoices')}>
                  <Receipt size={15} /> Billing &amp; Zoho
                </button>
              ) : (
                <button type="button" className="btn btn-secondary" onClick={() => onNavigate('partners')}>
                  <Building2 size={15} /> Partners
                </button>
              )}
            </div>
          </div>
        </section>
      </div>

      {drawerQueue && createPortal(
        <div className="slide-drawer-backdrop" onClick={() => setDrawerQueue(null)}>
          <div className="slide-drawer" onClick={(e) => e.stopPropagation()}>
            <div className="card-header">
              <div>
                <h3 className="card-title">{drawerQueue.title}</h3>
                <p className="card-subtitle">{drawerQueue.items.length} store(s) currently waiting</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDrawerQueue(null)}>
                <X size={18} />
              </button>
            </div>
            <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {drawerQueue.items.length === 0 ? (
                <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
                  All clear — zero stores in this queue right now.
                </div>
              ) : (
                drawerQueue.items.map((item) => (
                  <div
                    key={item.poStoreId}
                    style={{
                      padding: 14,
                      borderRadius: 13,
                      border: '1px solid var(--border-light)',
                      background: 'rgba(255,255,255,0.72)',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 12,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>
                        <span className="mono">{item.storeCode}</span> · {item.storeName}
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                        PO #{item.poNo} · {item.city} ({item.region}) · Since {item.sinceDate}
                      </div>
                      <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                        <span className={`badge ${item.daysWaiting >= 5 ? 'badge-rose' : 'badge-amber'} mono`}>
                          {item.daysWaiting}d waiting
                        </span>
                        {item.isOnHold && (
                          <span className="badge badge-rose">
                            <PauseCircle size={11} /> On Hold
                          </span>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => {
                        setDrawerQueue(null);
                        setSelectedStoreId(item.poStoreId);
                      }}
                    >
                      Open Timeline
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
