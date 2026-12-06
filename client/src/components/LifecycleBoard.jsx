import React, { useEffect, useState } from 'react';
import { Search, RefreshCw, Eye, PauseCircle } from 'lucide-react';
import { apiRequest } from '../api/client.js';
import { StoreTimelineView } from './StoreTimelineView.jsx';

const STAGE_LABELS = {
  1: 'PO Received',
  2: 'Dispatched',
  3: 'Delivered',
  4: 'Assigned',
  5: 'Installed',
  6: 'Report Signed',
  7: 'Onboarded / Live',
  8: 'Invoice Raised',
  9: 'Submitted',
  10: 'Client Approved',
  11: 'Payment Received',
};

export function LifecycleBoard({ user }) {
  const [rows, setRows] = useState([]);
  const [query, setQuery] = useState('');
  const [stageFilter, setStageFilter] = useState('');
  const [onlyHold, setOnlyHold] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedStoreId, setSelectedStoreId] = useState(null);

  async function loadRows() {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(
        `/api/po-stores?q=${encodeURIComponent(query)}&stage=${encodeURIComponent(stageFilter)}&onHold=${onlyHold ? '1' : ''}`
      );
      setRows(res.poStores || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRows();
  }, [stageFilter, onlyHold]);

  if (selectedStoreId) {
    return (
      <StoreTimelineView
        poStoreId={selectedStoreId}
        user={user}
        onBack={() => {
          setSelectedStoreId(null);
          loadRows();
        }}
      />
    );
  }

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Store Rollout &amp; Milestones ({rows.length})</h3>
          <p className="card-subtitle">
            Manage dispatches, site installations, holds, replacement kits, and store-level billing milestones
          </p>
        </div>
      </div>

      <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)' }}>
        <form
          className="toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            loadRows();
          }}
        >
          <div className="search-box">
            <Search size={15} />
            <input
              className="input"
              placeholder="Search PO#, store code, store name, city..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          <select className="select" value={stageFilter} onChange={(e) => setStageFilter(e.target.value)}>
            <option value="">All Stages (1–11)</option>
            {Object.entries(STAGE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>Stage {k}: {v}</option>
            ))}
          </select>

          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 600 }}>
            <input type="checkbox" checked={onlyHold} onChange={(e) => setOnlyHold(e.target.checked)} />
            On Hold Only
          </label>

          <button type="submit" className="btn btn-secondary">
            <RefreshCw size={14} /> Apply
          </button>
        </form>
      </div>

      {error && (
        <div style={{ padding: 16 }}>
          <div className="alert-box alert-error">{error}</div>
        </div>
      )}

      {loading ? (
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading PO-stores...</div>
      ) : rows.length === 0 ? (
        <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
          No PO-stores found. Import or create a Purchase Order first.
        </div>
      ) : (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>PO # &amp; Brand</th>
                  <th>Store</th>
                  <th>Latest Docket</th>
                  <th>Current Stage</th>
                  <th>Hold Status</th>
                  <th style={{ textAlign: 'right' }}>Timeline</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <div className="mono" style={{ fontWeight: 700 }}>{r.po_no}</div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{r.brand}</div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        <span className="mono">{r.store_code}</span> · {r.store_name}
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {r.city}, {r.state} ({r.region})
                      </div>
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>{r.latest_docket_no || '—'}</td>
                    <td>
                      <span className="badge badge-indigo">
                        Stage {r.current_stage}: {STAGE_LABELS[r.current_stage] || `Stage ${r.current_stage}`}
                      </span>
                    </td>
                    <td>
                      {r.is_on_hold ? (
                        <span className="badge badge-rose">
                          <PauseCircle size={12} /> {r.active_hold_owner}: {r.active_hold_reason}
                        </span>
                      ) : (
                        <span className="badge badge-emerald">Active</span>
                      )}
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => setSelectedStoreId(r.id)}>
                        <Eye size={14} /> Open Timeline
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mobile-cards">
            {rows.map((r) => (
              <div key={r.id} className="mobile-record-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <strong className="mono">PO #{r.po_no} · {r.store_code}</strong>
                  <span className="badge badge-indigo">Stage {r.current_stage}</span>
                </div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{r.store_name}</div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8 }}>
                  {r.city}, {r.state} · Docket: {r.latest_docket_no || 'Pending'}
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  {r.is_on_hold ? (
                    <span className="badge badge-rose">On Hold</span>
                  ) : (
                    <span className="badge badge-emerald">Active</span>
                  )}
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => setSelectedStoreId(r.id)}>
                    Timeline
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
