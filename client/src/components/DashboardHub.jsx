import React, { useEffect, useState } from 'react';
import {
  FileSpreadsheet,
  RefreshCw,
  HardDriveDownload,
  Lock,
  PauseCircle,
  Clock,
  AlertCircle,
  Eye,
  BarChart3,
} from 'lucide-react';
import { apiRequest, getStoredToken } from '../api/client.js';
import { StoreTimelineView } from './StoreTimelineView.jsx';

export function DashboardHub({ user }) {
  const [viewTab, setViewTab] = useState('pipeline'); // 'pipeline' | 'poSummary' | 'actionLists' | 'turnaround'
  const [actionQueue, setActionQueue] = useState('deliveredNotInstalled');
  const [turnaroundMode, setTurnaroundMode] = useState('both'); // 'both' | 'total' | 'net'
  const [slaThresholdDays, setSlaThresholdDays] = useState(5);
  const [filterOpts, setFilterOpts] = useState({ clients: [], brands: [], pos: [], regions: [], vendors: [] });
  const [filters, setFilters] = useState({
    clientId: '',
    brand: '',
    poId: '',
    stateRegion: '',
    vendorId: '',
    fromDate: '',
    toDate: '',
  });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [timelineStoreId, setTimelineStoreId] = useState(null);

  function buildQueryString(f) {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(f)) {
      if (v) params.set(k, v);
    }
    return params.toString();
  }

  async function loadDashboard(customFilters = filters) {
    setLoading(true);
    setError('');
    try {
      const qs = buildQueryString(customFilters);
      const [optsRes, dashRes] = await Promise.all([
        apiRequest('/api/dashboard/filters'),
        apiRequest(`/api/dashboard${qs ? `?${qs}` : ''}`),
      ]);
      setFilterOpts(optsRes);
      setData(dashRes);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDashboard();
  }, []);

  async function handleExportExcel() {
    const token = getStoredToken();
    const qs = buildQueryString(filters);
    const res = await fetch(`/api/dashboard/export.xlsx${qs ? `?${qs}` : ''}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bpf-po-tracker-${new Date().toISOString().slice(0, 10)}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleBackup() {
    setError('');
    setNotice('');
    try {
      const res = await apiRequest('/api/dashboard/backup', { method: 'POST' });
      setNotice(`Backup created: ${res.backup.dbBackupPath} (${res.backup.filesCopied} uploaded files synced).`);
    } catch (err) {
      setError(err.message);
    }
  }

  function handleReset() {
    const empty = { clientId: '', brand: '', poId: '', stateRegion: '', vendorId: '', fromDate: '', toDate: '' };
    setFilters(empty);
    loadDashboard(empty);
  }

  if (timelineStoreId) {
    return (
      <StoreTimelineView
        poStoreId={timelineStoreId}
        user={user}
        onBack={() => {
          setTimelineStoreId(null);
          loadDashboard();
        }}
      />
    );
  }

  const pipeline = data?.pipeline || { stages: [], onHoldTotal: 0, onHoldByReason: [], onHoldByOwner: [] };
  const poSummary = data?.poSummary || [];
  const actionLists = data?.actionLists || {
    deliveredNotInstalled: [],
    installedWithoutSignedReport: [],
    liveNotInvoiced: [],
    invoicedNotSubmitted: [],
    submittedNotApproved: [],
    approvedNotPaid: [],
    overdueHolds: [],
  };
  const turnaround = data?.turnaround || [];

  const totalActionCount =
    actionLists.deliveredNotInstalled.length +
    actionLists.installedWithoutSignedReport.length +
    actionLists.liveNotInvoiced.length +
    actionLists.invoicedNotSubmitted.length +
    (actionLists.submittedNotApproved?.length || 0) +
    (actionLists.approvedNotPaid?.length || 0) +
    (actionLists.overdueHolds?.length || 0);

  const currentActionItems = actionLists[actionQueue] || [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
            <span className="badge" style={{ background: 'rgba(56,189,248,0.28)', color: '#e0f2fe', borderColor: 'rgba(186,230,253,0.3)' }}>
              Operations &amp; Revenue SLA Hub
            </span>
            <span className="badge" style={{ background: 'rgba(20,184,166,0.28)', color: '#ccfbf1', borderColor: 'rgba(153,246,228,0.3)' }}>
              {data?.totalPoStores ?? 0} Tracked Stores
            </span>
          </div>
          <h2>Lifecycle Analytics &amp; Turnaround SLA</h2>
          <p>
            Identify delayed installations, separate internal SLA time from client site holds, and export executive Excel workbooks.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary" onClick={handleExportExcel}>
            <FileSpreadsheet size={15} /> Export Excel (.xlsx)
          </button>
          {user.role === 'admin' && (
            <button
              type="button"
              className="btn"
              style={{ background: 'rgba(255,255,255,0.12)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}
              onClick={handleBackup}
            >
              <HardDriveDownload size={15} /> Off-Device Backup
            </button>
          )}
        </div>
      </section>

      {error && <div className="alert-box alert-error">{error}</div>}
      {notice && <div className="alert-box alert-info">{notice}</div>}

      {/* Global Filter Bar */}
      <section className="card card-padded" style={{ padding: '14px 18px' }}>
        <form
          className="toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            loadDashboard();
          }}
        >
          <select className="select" value={filters.clientId} onChange={(e) => setFilters({ ...filters, clientId: e.target.value })}>
            <option value="">All Clients</option>
            {filterOpts.clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>

          <select className="select" value={filters.brand} onChange={(e) => setFilters({ ...filters, brand: e.target.value })}>
            <option value="">All Brands</option>
            {filterOpts.brands.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>

          <select className="select" value={filters.poId} onChange={(e) => setFilters({ ...filters, poId: e.target.value })}>
            <option value="">All POs</option>
            {filterOpts.pos.map((p) => <option key={p.id} value={p.id}>PO #{p.po_no} ({p.brand})</option>)}
          </select>

          <select className="select" value={filters.stateRegion} onChange={(e) => setFilters({ ...filters, stateRegion: e.target.value })}>
            <option value="">All States / Regions</option>
            {filterOpts.regions.map((r) => (
              <option key={`${r.region}-${r.state}`} value={r.region}>
                {r.state} ({r.region})
              </option>
            ))}
          </select>

          <select className="select" value={filters.vendorId} onChange={(e) => setFilters({ ...filters, vendorId: e.target.value })}>
            <option value="">All Vendors</option>
            {filterOpts.vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>

          <input type="date" className="input" title="From PO Received Date" value={filters.fromDate} onChange={(e) => setFilters({ ...filters, fromDate: e.target.value })} />
          <input type="date" className="input" title="To PO Received Date" value={filters.toDate} onChange={(e) => setFilters({ ...filters, toDate: e.target.value })} />

          <button type="submit" className="btn btn-primary btn-sm">
            <RefreshCw size={13} /> Apply
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleReset}>
            Reset
          </button>
        </form>
      </section>

      {/* Main View Switcher */}
      <div className="card">
        <div className="card-header">
          <div className="tabs" style={{ flexWrap: 'wrap' }}>
            <button type="button" className={`tab-btn ${viewTab === 'pipeline' ? 'active' : ''}`} onClick={() => setViewTab('pipeline')}>
              Rollout Pipeline ({data?.totalPoStores ?? 0})
            </button>
            <button type="button" className={`tab-btn ${viewTab === 'poSummary' ? 'active' : ''}`} onClick={() => setViewTab('poSummary')}>
              PO Summary ({poSummary.length})
            </button>
            <button type="button" className={`tab-btn ${viewTab === 'actionLists' ? 'active' : ''}`} onClick={() => setViewTab('actionLists')}>
              Action Queues ({totalActionCount})
            </button>
            <button type="button" className={`tab-btn ${viewTab === 'turnaround' ? 'active' : ''}`} onClick={() => setViewTab('turnaround')}>
              <Clock size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} />
              Turnaround Times
            </button>
          </div>
        </div>

        {loading ? (
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Calculating metrics...</div>
        ) : viewTab === 'pipeline' ? (
          <div className="card-padded" style={{ display: 'grid', gap: 20 }}>
            <div className="grid-2">
              <div style={{ display: 'grid', gap: 10 }}>
                <strong style={{ fontSize: 13 }}>STAGE DISTRIBUTION (STAGES 1–11)</strong>
                {pipeline.stages.map((st) => {
                  const pct = data?.totalPoStores ? Math.round((st.total / data.totalPoStores) * 100) : 0;
                  return (
                    <div key={st.stage} style={{ display: 'grid', gap: 4 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                        <span>
                          <strong>Stage {st.stage}:</strong> {st.label}
                        </span>
                        <span className="mono">
                          <strong>{st.total}</strong>
                          {st.onHold > 0 ? <span style={{ color: 'var(--accent-rose)' }}> ({st.onHold} on hold)</span> : ''}
                        </span>
                      </div>
                      <div className="progress-track">
                        <div className="progress-fill" style={{ width: `${pct}%`, background: st.onHold > 0 ? '#f59e0b' : 'linear-gradient(90deg, #0ea5e9, #0d9488)' }} />
                      </div>
                    </div>
                  );
                })}
              </div>

              <div style={{ display: 'grid', gap: 16, alignContent: 'start' }}>
                <div style={{ padding: 16, borderRadius: 12, border: '1px solid var(--border-light)', background: 'var(--bg-subtle)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                    <strong style={{ fontSize: 13 }}>
                      <PauseCircle size={15} style={{ marginRight: 6, verticalAlign: '-2px', color: 'var(--accent-rose)' }} />
                      ON-HOLD STORES BY REASON ({pipeline.onHoldTotal})
                    </strong>
                  </div>
                  {pipeline.onHoldByReason.length === 0 ? (
                    <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No stores currently on hold.</div>
                  ) : (
                    <div style={{ display: 'grid', gap: 8 }}>
                      {pipeline.onHoldByReason.map((item) => (
                        <div key={item.reason} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                          <span>{item.reason}</span>
                          <span className="badge badge-rose mono">{item.count}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div style={{ padding: 16, borderRadius: 12, border: '1px solid var(--border-light)', background: '#fff' }}>
                  <strong style={{ fontSize: 13, display: 'block', marginBottom: 10 }}>DELAY OWNERSHIP (&ldquo;OURS&rdquo; VS. &ldquo;THEIRS&rdquo;)</strong>
                  {pipeline.onHoldByOwner.length === 0 ? (
                    <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No active hold delays.</div>
                  ) : (
                    <div style={{ display: 'grid', gap: 8 }}>
                      {pipeline.onHoldByOwner.map((o) => (
                        <div key={o.ownerSide} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                          <span>
                            {o.ownerSide}{' '}
                            <span className={`badge ${o.bucket === 'theirs' ? 'badge-amber' : 'badge-indigo'}`} style={{ marginLeft: 6 }}>
                              {o.bucket === 'theirs' ? 'Theirs (Client)' : 'Ours'}
                            </span>
                          </span>
                          <strong className="mono">{o.count}</strong>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : viewTab === 'poSummary' ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PO # &amp; Client</th>
                    <th>Stores (Total / Live / Invoiced)</th>
                    <th>Value Billed vs. Remaining</th>
                    <th>Oldest Open Store</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {poSummary.map((p) => (
                    <tr key={p.po_id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>PO #{p.po_no}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{p.client_name} · {p.brand}</div>
                      </td>
                      <td className="mono" style={{ fontSize: 13 }}>
                        <strong>{p.stores_total}</strong> / {p.stores_live} / <strong>{p.stores_invoiced}</strong>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {p.value_billed === null ? (
                          <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                        ) : (
                          <div>
                            <div style={{ color: 'var(--accent-emerald)', fontWeight: 700 }}>
                              Billed: ₹{Number(p.value_billed).toLocaleString('en-IN')}
                            </div>
                            <div style={{ color: 'var(--text-muted)' }}>
                              Rem: ₹{Number(p.value_remaining).toLocaleString('en-IN')}
                            </div>
                          </div>
                        )}
                      </td>
                      <td>
                        {p.oldest_open_store ? (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setTimelineStoreId(p.oldest_open_store.poStoreId)}
                          >
                            <span className="mono">{p.oldest_open_store.storeCode}</span> · {p.oldest_open_store.daysOpen}d open
                          </button>
                        ) : (
                          <span className="badge badge-emerald">All Billed</span>
                        )}
                      </td>
                      <td>
                        <span className={`badge ${p.status === 'fully_billed' ? 'badge-emerald' : p.status === 'partially_billed' ? 'badge-amber' : 'badge-sky'}`}>
                          {p.status.replace('_', ' ')}
                        </span>
                      </td>
                    </tr>
                  ))}
                  {poSummary.length === 0 && (
                    <tr><td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>No POs match active filters.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {poSummary.map((p) => (
                <div key={p.po_id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong className="mono">PO #{p.po_no}</strong>
                    <span className="badge badge-sky">{p.status.replace('_', ' ')}</span>
                  </div>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>{p.client_name} · {p.brand}</div>
                  <div className="mono" style={{ fontSize: 12, marginTop: 4 }}>
                    Stores: {p.stores_total} total / {p.stores_live} live / {p.stores_invoiced} invoiced
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 8 }}>
                    <span className="mono" style={{ fontSize: 12 }}>
                      {p.value_billed === null ? 'Values Masked' : `Billed ₹${Number(p.value_billed).toLocaleString('en-IN')}`}
                    </span>
                    {p.oldest_open_store && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setTimelineStoreId(p.oldest_open_store.poStoreId)}>
                        Oldest: {p.oldest_open_store.daysOpen}d
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : viewTab === 'actionLists' ? (
          <div>
            <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { key: 'deliveredNotInstalled', label: `Delivered Not Installed (${actionLists.deliveredNotInstalled.length})` },
                  { key: 'installedWithoutSignedReport', label: `Installed No Signed Report (${actionLists.installedWithoutSignedReport.length})` },
                  { key: 'liveNotInvoiced', label: `Live Not Invoiced (${actionLists.liveNotInvoiced.length})` },
                  { key: 'invoicedNotSubmitted', label: `Invoiced Not Submitted (${actionLists.invoicedNotSubmitted.length})` },
                  { key: 'submittedNotApproved', label: `Submitted Awaiting Approval (${actionLists.submittedNotApproved?.length || 0})` },
                  { key: 'approvedNotPaid', label: `Approved Awaiting Payment (${actionLists.approvedNotPaid?.length || 0})` },
                  { key: 'overdueHolds', label: `Overdue Holds (${actionLists.overdueHolds?.length || 0})` },
                ].map((q) => (
                  <button
                    key={q.key}
                    type="button"
                    className={`btn btn-sm ${actionQueue === q.key ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => setActionQueue(q.key)}
                  >
                    {q.label}
                  </button>
                ))}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 230 }}>
                <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                  SLA Alert: <strong className="mono">{slaThresholdDays}d</strong>
                </span>
                <input
                  type="range"
                  min={1}
                  max={21}
                  value={slaThresholdDays}
                  onChange={(e) => setSlaThresholdDays(Number(e.target.value))}
                  className="ocean-slider"
                  style={{ '--slider-pct': `${Math.round(((slaThresholdDays - 1) / 20) * 100)}%`, width: 120 }}
                  aria-label="SLA Alert Threshold Days"
                />
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PO # &amp; Brand</th>
                    <th>Store</th>
                    <th>Location</th>
                    <th>Since Date</th>
                    <th>Days Waiting</th>
                    <th style={{ textAlign: 'right' }}>Timeline</th>
                  </tr>
                </thead>
                <tbody>
                  {currentActionItems.map((item) => (
                    <tr key={item.poStoreId}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>PO #{item.poNo}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{item.clientName} · {item.brand}</div>
                      </td>
                      <td>
                        <span className="mono" style={{ fontWeight: 700 }}>{item.storeCode}</span> · {item.storeName}
                        {item.isOnHold && <span className="badge badge-rose" style={{ marginLeft: 6 }}>On Hold</span>}
                      </td>
                      <td>{item.city} ({item.region})</td>
                      <td className="mono" style={{ fontSize: 12 }}>{item.sinceDate}</td>
                      <td>
                        <span className={`badge ${item.daysWaiting >= slaThresholdDays ? 'badge-rose' : item.daysWaiting >= Math.max(1, Math.floor(slaThresholdDays / 2)) ? 'badge-amber' : 'badge-sky'} mono`}>
                          <AlertCircle size={12} /> {item.daysWaiting}d waiting
                        </span>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <button type="button" className="btn btn-primary btn-sm" onClick={() => setTimelineStoreId(item.poStoreId)}>
                          <Eye size={13} /> Open Timeline
                        </button>
                      </td>
                    </tr>
                  ))}
                  {currentActionItems.length === 0 && (
                    <tr><td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>Zero stores waiting in this queue.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {currentActionItems.map((item) => (
                <div key={item.poStoreId} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong className="mono">PO #{item.poNo} · {item.storeCode}</strong>
                    <span className="badge badge-amber mono">{item.daysWaiting}d waiting</span>
                  </div>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>{item.storeName}</div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 8 }}>
                    <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>Since {item.sinceDate}</span>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => setTimelineStoreId(item.poStoreId)}>
                      Timeline
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div>
            <div style={{ padding: '12px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <span style={{ fontSize: 13, fontWeight: 600 }}>
                <BarChart3 size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
                9 Lifecycle Turnaround Metrics (in days)
              </span>
              <div className="tabs">
                <button type="button" className={`tab-btn ${turnaroundMode === 'both' ? 'active' : ''}`} onClick={() => setTurnaroundMode('both')}>Both</button>
                <button type="button" className={`tab-btn ${turnaroundMode === 'total' ? 'active' : ''}`} onClick={() => setTurnaroundMode('total')}>Total Days</button>
                <button type="button" className={`tab-btn ${turnaroundMode === 'net' ? 'active' : ''}`} onClick={() => setTurnaroundMode('net')}>Excl. Client Holds</button>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Metric &amp; What It Shows</th>
                    <th>Stores (n)</th>
                    {turnaroundMode !== 'net' && <th>Total Days (Avg / Med / Worst)</th>}
                    {turnaroundMode !== 'total' && <th>Excl. Client Holds (Avg / Med / Worst)</th>}
                  </tr>
                </thead>
                <tbody>
                  {turnaround.map((t) => (
                    <tr key={t.key}>
                      <td>
                        <div style={{ fontWeight: 700 }}>{t.label}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{t.insight}</div>
                      </td>
                      <td className="mono">{t.total.count}</td>
                      {turnaroundMode !== 'net' && (
                        <td className="mono">
                          {t.total.count === 0 ? '—' : `${t.total.avg}d / ${t.total.median}d / ${t.total.worst}d`}
                        </td>
                      )}
                      {turnaroundMode !== 'total' && (
                        <td className="mono" style={{ color: 'var(--accent-emerald)', fontWeight: 600 }}>
                          {t.exclClientHolds.count === 0 ? '—' : `${t.exclClientHolds.avg}d / ${t.exclClientHolds.median}d / ${t.exclClientHolds.worst}d`}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {turnaround.map((t) => (
                <div key={t.key} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong style={{ fontSize: 13 }}>{t.label}</strong>
                    <span className="badge badge-slate mono">n={t.total.count}</span>
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>{t.insight}</div>
                  {t.total.count > 0 && (
                    <div className="mono" style={{ fontSize: 12 }}>
                      <div>Total: {t.total.avg}d / {t.total.median}d / {t.total.worst}d</div>
                      <div style={{ color: 'var(--accent-emerald)' }}>
                        Net (excl. client): {t.exclClientHolds.avg}d / {t.exclClientHolds.median}d / {t.exclClientHolds.worst}d
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
