import React, { useEffect, useState } from 'react';
import { Plus, Search, RefreshCw, Eye, Trash2, Lock } from 'lucide-react';
import { apiRequest } from '../api/client.js';
import { PoIntakeModal } from './PoIntakeModal.jsx';
import { PoDetailView } from './PoDetailView.jsx';

export function PurchaseOrders({ user }) {
  const [pos, setPos] = useState([]);
  const [clients, setClients] = useState([]);
  const [storesMaster, setStoresMaster] = useState([]);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showIntake, setShowIntake] = useState(false);
  const [selectedPoId, setSelectedPoId] = useState(null);

  const canCreate = user.role === 'admin' || user.role === 'operations';

  async function loadAll() {
    setLoading(true);
    setError('');
    try {
      const [poRes, clRes, stRes] = await Promise.all([
        apiRequest(`/api/pos?q=${encodeURIComponent(query)}&status=${encodeURIComponent(statusFilter)}`),
        apiRequest('/api/dispatch/clients'),
        apiRequest('/api/dispatch/stores'),
      ]);
      setPos(poRes.pos || []);
      setClients(clRes.clients || []);
      setStoresMaster(stRes.stores || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, [statusFilter]);

  async function handleSoftDelete(po) {
    try {
      await apiRequest(`/api/pos/${po.id}`, { method: 'DELETE' });
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  if (selectedPoId) {
    return <PoDetailView poId={selectedPoId} user={user} onBack={() => { setSelectedPoId(null); loadAll(); }} />;
  }

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Client Purchase Orders ({pos.length})</h3>
            <p className="card-subtitle">
              Multi-store PO registry — never auto-closes while any PO-store remains un-invoiced
            </p>
          </div>
          {canCreate && (
            <button type="button" className="btn btn-primary" onClick={() => setShowIntake(true)}>
              <Plus size={15} /> New / Import PO
            </button>
          )}
        </div>

        <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)' }}>
          <form
            className="toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              loadAll();
            }}
          >
            <div className="search-box">
              <Search size={15} />
              <input
                className="input"
                placeholder="Search PO number, client, brand..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>

            <select
              className="select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter PO status"
            >
              <option value="">All Billing Statuses</option>
              <option value="open">Open</option>
              <option value="partially_billed">Partially Billed</option>
              <option value="fully_billed">Fully Billed</option>
              <option value="closed">Closed</option>
            </select>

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
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading purchase orders...</div>
        ) : pos.length === 0 ? (
          <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
            No Purchase Orders yet. {canCreate ? 'Click "New / Import PO" to upload a Landmark PDF, import CSV, or create manually.' : ''}
          </div>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PO # &amp; Source</th>
                    <th>Client &amp; Brand</th>
                    <th>Stores Progress</th>
                    <th>Value (Billed / Remaining)</th>
                    <th>Status</th>
                    <th style={{ textAlign: 'right' }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {pos.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>{p.po_no}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                          Rcvd: {p.po_received_date} · {p.source_type.toUpperCase()}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{p.client_name}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{p.brand}</div>
                      </td>
                      <td style={{ fontSize: 12 }}>
                        <div>
                          <strong>{p.total_stores}</strong> total · <strong>{p.live_stores}</strong> live ·{' '}
                          <strong>{p.invoiced_stores}</strong> invoiced
                        </div>
                        <div className="progress-track" style={{ marginTop: 6, maxWidth: 180 }}>
                          <div
                            className="progress-fill"
                            style={{
                              width: `${p.total_stores ? (p.invoiced_stores / p.total_stores) * 100 : 0}%`,
                              background: 'linear-gradient(90deg, #0ea5e9, #0d9488)',
                            }}
                          />
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {p.total_value === null ? (
                          <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                        ) : (
                          <div>
                            <div>Total: ₹{Number(p.total_value).toLocaleString('en-IN')}</div>
                            <div style={{ color: 'var(--text-muted)' }}>
                              Rem: ₹{Number(p.value_remaining).toLocaleString('en-IN')}
                            </div>
                          </div>
                        )}
                      </td>
                      <td>
                        <span className={`badge ${p.status === 'fully_billed' ? 'badge-emerald' : p.status === 'partially_billed' ? 'badge-amber' : 'badge-sky'}`}>
                          {p.status.replace('_', ' ')}
                        </span>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: 6 }}>
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedPoId(p.id)}>
                            <Eye size={14} /> View
                          </button>
                          {user.role === 'admin' && p.invoiced_stores === 0 && (
                            <button
                              type="button"
                              className="btn btn-danger-soft btn-sm"
                              title="Soft-delete PO"
                              onClick={() => handleSoftDelete(p)}
                            >
                              <Trash2 size={14} />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {pos.map((p) => (
                <div key={p.id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                    <strong className="mono">PO #{p.po_no}</strong>
                    <span className="badge badge-sky">{p.status.replace('_', ' ')}</span>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{p.client_name} · {p.brand}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                    {p.total_stores} stores · {p.live_stores} live · {p.invoiced_stores} invoiced
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10 }}>
                    <span className="mono" style={{ fontSize: 12 }}>
                      {p.total_value === null ? 'Values Masked' : `₹${Number(p.total_value).toLocaleString('en-IN')}`}
                    </span>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedPoId(p.id)}>
                      View Stores
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {showIntake && (
        <PoIntakeModal
          clients={clients}
          storesMaster={storesMaster}
          onClose={() => setShowIntake(false)}
          onCreated={() => {
            setShowIntake(false);
            loadAll();
          }}
        />
      )}
    </div>
  );
}
