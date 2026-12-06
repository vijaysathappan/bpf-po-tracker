import React, { useEffect, useState } from 'react';
import { Search, Plus, Truck, Store, RefreshCw, X } from 'lucide-react';
import { apiRequest } from '../api/client.js';

const STATUS_BADGES = {
  delivered: { label: 'Delivered', cls: 'badge-emerald' },
  in_transit: { label: 'In Transit', cls: 'badge-sky' },
  dispatched: { label: 'Dispatched', cls: 'badge-indigo' },
  rto_faulty: { label: 'Faulty / RTO', cls: 'badge-rose' },
};

export function DispatchDirectory({ user }) {
  const [subTab, setSubTab] = useState('shipments');
  const [shipments, setShipments] = useState([]);
  const [stores, setStores] = useState([]);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showNewModal, setShowNewModal] = useState(false);
  const [editingShipment, setEditingShipment] = useState(null);

  const canCreateShipment = user.role === 'admin' || user.role === 'operations';

  async function loadData() {
    setLoading(true);
    setError('');
    try {
      const [shipRes, storeRes] = await Promise.all([
        apiRequest(`/api/dispatch/shipments?q=${encodeURIComponent(query)}&status=${encodeURIComponent(statusFilter)}`),
        apiRequest(`/api/dispatch/stores?q=${encodeURIComponent(query)}`),
      ]);
      setShipments(shipRes.shipments || []);
      setStores(storeRes.stores || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, [statusFilter]);

  function handleSearchSubmit(e) {
    e.preventDefault();
    loadData();
  }

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Courier Dispatch &amp; Shared Store Master</h3>
            <p className="card-subtitle">
              Existing Dispatch Management records reused by ID across PO-store lifecycles
            </p>
          </div>

          <div className="toolbar">
            <div className="tabs">
              <button
                type="button"
                className={`tab-btn ${subTab === 'shipments' ? 'active' : ''}`}
                onClick={() => setSubTab('shipments')}
              >
                <Truck size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
                Shipments ({shipments.length})
              </button>
              <button
                type="button"
                className={`tab-btn ${subTab === 'stores' ? 'active' : ''}`}
                onClick={() => setSubTab('stores')}
              >
                <Store size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
                Stores ({stores.length})
              </button>
            </div>

            {canCreateShipment && (
              <button type="button" className="btn btn-primary" onClick={() => setShowNewModal(true)}>
                <Plus size={15} /> Log Dispatch
              </button>
            )}
          </div>
        </div>

        <div style={{ padding: '14px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)' }}>
          <form onSubmit={handleSearchSubmit} className="toolbar">
            <div className="search-box">
              <Search size={15} />
              <input
                type="text"
                className="input"
                placeholder="Search docket, Jetson serial, store code, city..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>

            {subTab === 'shipments' && (
              <select
                className="select"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by shipment status"
              >
                <option value="">All Courier Statuses</option>
                <option value="delivered">Delivered</option>
                <option value="in_transit">In Transit</option>
                <option value="dispatched">Dispatched</option>
                <option value="rto_faulty">Faulty / RTO</option>
              </select>
            )}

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
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading dispatch records...</div>
        ) : subTab === 'shipments' ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Docket &amp; Courier</th>
                    <th>Store</th>
                    <th>Kit Serials (Jetson / Router / SIM)</th>
                    <th>Dispatch / Delivery</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {shipments.map((sh) => {
                    const badge = STATUS_BADGES[sh.courier_status] || { label: sh.courier_status, cls: 'badge-slate' };
                    return (
                      <tr key={sh.id}>
                        <td>
                          <div className="mono" style={{ fontWeight: 700 }}>{sh.docket_no}</div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {sh.courier_partner}
                            {sh.is_replacement ? (
                              <span className="badge badge-amber" style={{ marginLeft: 8, padding: '2px 7px', fontSize: 10 }}>
                                Replacement
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>
                            <span className="mono">{sh.store_code}</span> · {sh.store_name}
                          </div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {sh.city}, {sh.state} ({sh.region})
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          <div>Edge: {sh.edge_serial}</div>
                          <div style={{ color: 'var(--text-muted)' }}>
                            Rtr: {sh.router_serial} · SIM: {sh.sim_iccid.slice(-6)}
                          </div>
                        </td>
                        <td style={{ fontSize: 12 }}>
                          <div>Sent: {sh.dispatch_date}</div>
                          <div style={{ color: 'var(--text-muted)' }}>
                            Deliv: {sh.delivery_date || 'Pending'}
                          </div>
                        </td>
                        <td>
                          <span className={`badge ${badge.cls}`}>{badge.label}</span>
                          {sh.received_by && (
                            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
                              By: {sh.received_by}
                            </div>
                          )}
                          {canCreateShipment && (
                            <div style={{ marginTop: 6 }}>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => setEditingShipment(sh)}
                              >
                                Update Status
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                  {shipments.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>
                        No shipments match your filter.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {shipments.map((sh) => {
                const badge = STATUS_BADGES[sh.courier_status] || { label: sh.courier_status, cls: 'badge-slate' };
                return (
                  <div key={sh.id} className="mobile-record-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                      <strong className="mono">{sh.docket_no}</strong>
                      <span className={`badge ${badge.cls}`}>{badge.label}</span>
                    </div>
                    <div style={{ fontSize: 13, fontWeight: 600 }}>
                      <span className="mono">{sh.store_code}</span> · {sh.store_name}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8 }}>
                      {sh.courier_partner} · {sh.city}, {sh.state}
                    </div>
                    <div className="mono" style={{ fontSize: 11, background: 'var(--bg-subtle)', padding: 8, borderRadius: 8 }}>
                      Edge: {sh.edge_serial} | Rtr: {sh.router_serial}
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Store &amp; Brand</th>
                    <th>Location</th>
                    <th>Store Manager</th>
                  </tr>
                </thead>
                <tbody>
                  {stores.map((st) => (
                    <tr key={st.id}>
                      <td className="mono" style={{ fontWeight: 700 }}>{st.store_code}</td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{st.store_name}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                          {st.brand} · {st.client_name}
                        </div>
                      </td>
                      <td>
                        <div>{st.city}, {st.state} ({st.region})</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{st.address}</div>
                      </td>
                      <td style={{ fontSize: 12 }}>
                        <div style={{ fontWeight: 600 }}>{st.manager_name}</div>
                        <div style={{ color: 'var(--text-muted)' }}>{st.manager_phone}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {stores.map((st) => (
                <div key={st.id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <span className="mono" style={{ fontWeight: 700 }}>{st.store_code}</span>
                    <span className="badge badge-indigo">{st.brand}</span>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{st.store_name}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                    {st.city}, {st.state} ({st.region})
                  </div>
                  <div style={{ fontSize: 12, marginTop: 6 }}>Mgr: {st.manager_name} ({st.manager_phone})</div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {showNewModal && (
        <NewShipmentModal
          stores={stores}
          onClose={() => setShowNewModal(false)}
          onCreated={() => {
            setShowNewModal(false);
            loadData();
          }}
        />
      )}

      {editingShipment && (
        <UpdateShipmentStatusModal
          shipment={editingShipment}
          onClose={() => setEditingShipment(null)}
          onUpdated={() => {
            setEditingShipment(null);
            loadData();
          }}
        />
      )}
    </div>
  );
}

function UpdateShipmentStatusModal({ shipment, onClose, onUpdated }) {
  const [form, setForm] = useState({
    courierStatus: shipment.courier_status || 'delivered',
    deliveryDate: shipment.delivery_date || new Date().toISOString().slice(0, 10),
    receivedBy: shipment.received_by || '',
    notes: shipment.notes || '',
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest(`/api/dispatch/shipments/${shipment.id}`, {
        method: 'PATCH',
        body: form,
      });
      onUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Update Courier Status · {shipment.docket_no}</h3>
            <p className="card-subtitle">Marking Delivered automatically updates linked stores cleanly</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 12 }}>
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Courier Status *</label>
                <select className="select" value={form.courierStatus} onChange={(e) => setForm({ ...form, courierStatus: e.target.value })}>
                  <option value="dispatched">Dispatched</option>
                  <option value="in_transit">In Transit</option>
                  <option value="delivered">Delivered</option>
                  <option value="rto_faulty">Faulty / RTO</option>
                </select>
              </div>
              <div className="form-field">
                <label>Delivery Date</label>
                <input type="date" className="input" value={form.deliveryDate} onChange={(e) => setForm({ ...form, deliveryDate: e.target.value })} />
              </div>
            </div>
            <div className="form-field">
              <label>Received By</label>
              <input className="input" placeholder="Store manager / security desk" value={form.receivedBy} onChange={(e) => setForm({ ...form, receivedBy: e.target.value })} />
            </div>
            <div className="form-field">
              <label>Remarks</label>
              <input className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Updating...' : 'Update Status'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function NewShipmentModal({ stores, onClose, onCreated }) {
  const [form, setForm] = useState({
    docketNo: '',
    courierPartner: 'DTDC',
    storeId: stores[0]?.id || '',
    dispatchDate: new Date().toISOString().slice(0, 10),
    edgeSerial: '',
    routerSerial: '',
    simIccid: '',
    isReplacement: false,
    notes: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await apiRequest('/api/dispatch/shipments', {
        method: 'POST',
        body: form,
      });
      onCreated();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Log Courier Dispatch</h3>
            <p className="card-subtitle">Creates a shipment record in the shared Dispatch table</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Docket Number *</label>
                <input
                  className="input mono"
                  placeholder="DTDC-TG-900201"
                  value={form.docketNo}
                  onChange={(e) => setForm({ ...form, docketNo: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>Courier Partner *</label>
                <select
                  className="select"
                  value={form.courierPartner}
                  onChange={(e) => setForm({ ...form, courierPartner: e.target.value })}
                >
                  <option value="DTDC">DTDC</option>
                  <option value="BlueDart">BlueDart</option>
                  <option value="Delhivery">Delhivery</option>
                  <option value="SafeExpress">SafeExpress</option>
                </select>
              </div>
              <div className="form-field">
                <label>Target Store *</label>
                <select
                  className="select"
                  value={form.storeId}
                  onChange={(e) => setForm({ ...form, storeId: Number(e.target.value) })}
                  required
                >
                  {stores.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.store_code} — {s.store_name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="form-field">
                <label>Dispatch Date *</label>
                <input
                  type="date"
                  className="input"
                  value={form.dispatchDate}
                  onChange={(e) => setForm({ ...form, dispatchDate: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>Jetson Edge Serial *</label>
                <input
                  className="input mono"
                  placeholder="JTS-2026-00501"
                  value={form.edgeSerial}
                  onChange={(e) => setForm({ ...form, edgeSerial: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>4G Router Serial *</label>
                <input
                  className="input mono"
                  placeholder="RTR-4G-8910"
                  value={form.routerSerial}
                  onChange={(e) => setForm({ ...form, routerSerial: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>SIM ICCID *</label>
                <input
                  className="input mono"
                  placeholder="8991000900112301"
                  value={form.simIccid}
                  onChange={(e) => setForm({ ...form, simIccid: e.target.value })}
                  required
                />
              </div>
              <div className="form-field" style={{ justifyContent: 'flex-end' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginBottom: 8 }}>
                  <input
                    type="checkbox"
                    checked={form.isReplacement}
                    onChange={(e) => setForm({ ...form, isReplacement: e.target.checked })}
                  />
                  Replacement unit for faulty device
                </label>
              </div>
            </div>
            <div className="form-field" style={{ marginTop: 12 }}>
              <label>Notes</label>
              <input
                className="input"
                placeholder="Optional dispatch notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
              />
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Saving...' : 'Save Dispatch'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
