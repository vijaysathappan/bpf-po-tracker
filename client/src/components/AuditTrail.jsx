import React, { useEffect, useState } from 'react';
import { Search, RefreshCw } from 'lucide-react';
import { apiRequest } from '../api/client.js';

export function AuditTrail() {
  const [logs, setLogs] = useState([]);
  const [entityType, setEntityType] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function loadLogs() {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(
        `/api/audit-logs?entityType=${encodeURIComponent(entityType)}&q=${encodeURIComponent(query)}&limit=100`
      );
      setLogs(res.logs || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadLogs();
  }, [entityType]);

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Immutable Activity Audit Log</h3>
          <p className="card-subtitle">Tracks every state mutation, login, override, and soft-delete</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={loadLogs}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)' }}>
        <form
          className="toolbar"
          onSubmit={(e) => {
            e.preventDefault();
            loadLogs();
          }}
        >
          <div className="search-box">
            <Search size={15} />
            <input
              className="input"
              placeholder="Search actor email, action, value..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <select
            className="select"
            value={entityType}
            onChange={(e) => setEntityType(e.target.value)}
            aria-label="Filter by entity type"
          >
            <option value="">All Entities</option>
            <option value="po">Purchase Order</option>
            <option value="po_store">PO-Store Lifecycle</option>
            <option value="invoice">Invoice / Zoho Sync</option>
            <option value="auth">Auth / OTP</option>
            <option value="shipment">Shipment</option>
            <option value="user">User / RBAC</option>
            <option value="vendor">Vendor</option>
            <option value="system">System</option>
          </select>
          <button type="submit" className="btn btn-secondary">Filter</button>
        </form>
      </div>

      {error && (
        <div style={{ padding: 16 }}>
          <div className="alert-box alert-error">{error}</div>
        </div>
      )}

      {loading ? (
        <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>Loading audit logs...</div>
      ) : (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Timestamp (UTC)</th>
                  <th>Actor</th>
                  <th>Entity &amp; Action</th>
                  <th>Change Detail</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td className="mono" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>{log.created_at}</td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{log.actor_email}</div>
                      <span className="badge badge-slate" style={{ fontSize: 10, padding: '2px 7px' }}>
                        {log.actor_role}
                      </span>
                    </td>
                    <td>
                      <span className="badge badge-indigo">{log.entity_type}</span>{' '}
                      <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>{log.action}</span>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {log.field_name ? (
                        <span>
                          <span className="mono">{log.field_name}</span>:{' '}
                          <span style={{ color: 'var(--text-muted)' }}>{log.old_value || '—'}</span> →{' '}
                          <strong>{log.new_value || '—'}</strong>
                        </span>
                      ) : (
                        <span>{log.new_value || `Entity #${log.entity_id}`}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mobile-cards">
            {logs.map((log) => (
              <div key={log.id} className="mobile-record-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <span className="badge badge-indigo">{log.entity_type}</span>
                  <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>{log.created_at}</span>
                </div>
                <div className="mono" style={{ fontSize: 12, fontWeight: 700 }}>{log.action}</div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{log.actor_email}</div>
                {log.new_value && (
                  <div style={{ fontSize: 12, marginTop: 6, background: 'var(--bg-subtle)', padding: 6, borderRadius: 6 }}>
                    {log.field_name ? `${log.field_name}: ${log.old_value} → ${log.new_value}` : log.new_value}
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
