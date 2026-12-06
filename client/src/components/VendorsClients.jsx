import React, { useEffect, useState } from 'react';
import { Building2, Wrench, MailCheck, Plus, X, Lock, Pencil } from 'lucide-react';
import { apiRequest } from '../api/client.js';
import { TemplateEditorModal } from './TemplateEditorModal.jsx';

export function VendorsClients({ user }) {
  const [clients, setClients] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showVendorModal, setShowVendorModal] = useState(false);
  const [showClientModal, setShowClientModal] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState(null);
  const [showNewTemplate, setShowNewTemplate] = useState(false);

  async function loadAll() {
    setLoading(true);
    setError('');
    try {
      const [cRes, vRes] = await Promise.all([
        apiRequest('/api/dispatch/clients'),
        apiRequest('/api/dispatch/vendors'),
      ]);
      setClients(cRes.clients || []);
      setTemplates(cRes.templates || []);
      setVendors(vRes.vendors || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      {error && <div className="alert-box alert-error">{error}</div>}

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <Building2 size={16} style={{ marginRight: 8, verticalAlign: '-2px' }} />
                Clients &amp; Billing Entities
              </h3>
              <p className="card-subtitle">Configured retail chains, GST rules, and stage policies</p>
            </div>
            {user.role === 'admin' && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowClientModal(true)}>
                <Plus size={14} /> Add Client
              </button>
            )}
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 12 }}>
            {loading ? (
              <div style={{ color: 'var(--text-muted)' }}>Loading clients...</div>
            ) : (
              clients.map((cl) => (
                <div
                  key={cl.id}
                  style={{
                    padding: 14,
                    borderRadius: 12,
                    border: '1px solid var(--border-light)',
                    background: 'var(--bg-subtle)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <strong style={{ fontSize: 14 }}>{cl.name}</strong>
                    <span className="badge badge-indigo">GST {cl.gst_state_rules?.default_gst_pct ?? 18}%</span>
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 3 }}>
                    Entity: {cl.billing_entity}
                  </div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
                    {(cl.brands || []).map((b) => (
                      <span key={b} className="badge badge-slate">{b}</span>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <MailCheck size={16} style={{ marginRight: 8, verticalAlign: '-2px' }} />
                Configured Invoice Email Templates
              </h3>
              <p className="card-subtitle">Automated client submission rules, recipients &amp; PDF merge order</p>
            </div>
            {user.role === 'admin' && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowNewTemplate(true)}>
                <Plus size={14} /> New Template
              </button>
            )}
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 12 }}>
            {templates.map((tpl) => (
              <div
                key={tpl.id}
                style={{
                  padding: 14,
                  borderRadius: 12,
                  border: '1px solid var(--border-light)',
                  background: '#fff',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8 }}>
                  <strong style={{ fontSize: 14 }}>{tpl.template_name}</strong>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <span className="badge badge-emerald">{tpl.is_active ? 'Active' : 'Paused'}</span>
                    {user.role === 'admin' && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEditingTemplate(tpl)}>
                        <Pencil size={12} /> Edit
                      </button>
                    )}
                  </div>
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>
                  <strong>From:</strong> <span className="mono">{tpl.sender_mailbox}</span>
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 8 }}>
                  <strong>Subject:</strong>{' '}
                  <span className="mono" style={{ fontSize: 11 }}>{tpl.subject_pattern}</span>
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  Table Columns: {(tpl.table_columns || []).length} configured · Merged PDF:{' '}
                  <span className="mono">{tpl.attachment_rules?.merged_pdf_pattern}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">
              <Wrench size={16} style={{ marginRight: 8, verticalAlign: '-2px' }} />
              Installation Vendors ({vendors.length})
            </h3>
            <p className="card-subtitle">
              Third-party partners for Stage 4 assignment. Standard rate is visible only to Admin, Accounts &amp; Management.
            </p>
          </div>
          {user.role === 'admin' && (
            <button type="button" className="btn btn-primary" onClick={() => setShowVendorModal(true)}>
              <Plus size={15} /> Add Vendor
            </button>
          )}
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Vendor Name</th>
                <th>Cities Covered</th>
                <th>Contact</th>
                <th>Standard Rate</th>
              </tr>
            </thead>
            <tbody>
              {vendors.map((v) => (
                <tr key={v.id}>
                  <td style={{ fontWeight: 700 }}>{v.name}</td>
                  <td>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {(v.cities_covered || []).map((c) => (
                        <span key={c} className="badge badge-sky">{c}</span>
                      ))}
                    </div>
                  </td>
                  <td style={{ fontSize: 12 }}>
                    <div style={{ fontWeight: 600 }}>{v.contact_name}</div>
                    <div style={{ color: 'var(--text-muted)' }}>{v.contact_phone} · {v.contact_email}</div>
                  </td>
                  <td>
                    {v.standard_rate === null ? (
                      <span className="badge badge-amber">
                        <Lock size={12} /> Masked for {user.role}
                      </span>
                    ) : (
                      <span className="mono" style={{ fontWeight: 700 }}>
                        ₹{Number(v.standard_rate).toLocaleString('en-IN')}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mobile-cards">
          {vendors.map((v) => (
            <div key={v.id} className="mobile-record-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                <strong style={{ fontSize: 14 }}>{v.name}</strong>
                {v.standard_rate === null ? (
                  <span className="badge badge-amber">Masked</span>
                ) : (
                  <span className="mono" style={{ fontWeight: 700 }}>₹{Number(v.standard_rate).toLocaleString('en-IN')}</span>
                )}
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>
                {v.contact_name} · {v.contact_phone}
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {(v.cities_covered || []).map((c) => (
                  <span key={c} className="badge badge-sky">{c}</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>

      {showVendorModal && (
        <NewVendorModal
          onClose={() => setShowVendorModal(false)}
          onCreated={() => {
            setShowVendorModal(false);
            loadAll();
          }}
        />
      )}

      {showClientModal && (
        <NewClientModal
          onClose={() => setShowClientModal(false)}
          onCreated={() => {
            setShowClientModal(false);
            loadAll();
          }}
        />
      )}

      {(editingTemplate || showNewTemplate) && (
        <TemplateEditorModal
          template={editingTemplate}
          clients={clients}
          onClose={() => {
            setEditingTemplate(null);
            setShowNewTemplate(false);
          }}
          onSaved={() => {
            setEditingTemplate(null);
            setShowNewTemplate(false);
            loadAll();
          }}
        />
      )}
    </div>
  );
}

function NewVendorModal({ onClose, onCreated }) {
  const [form, setForm] = useState({
    name: '',
    citiesCovered: '',
    contactName: '',
    contactPhone: '',
    contactEmail: '',
    standardRate: '3500',
  });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest('/api/dispatch/vendors', {
        method: 'POST',
        body: {
          ...form,
          standardRate: Number(form.standardRate) || 0,
        },
      });
      onCreated();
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
          <h3 className="card-title">Add Installation Vendor</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Vendor Name *</label>
                <input
                  className="input"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>Standard Rate (INR)</label>
                <input
                  type="number"
                  className="input mono"
                  value={form.standardRate}
                  onChange={(e) => setForm({ ...form, standardRate: e.target.value })}
                />
              </div>
              <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                <label>Cities Covered (comma-separated)</label>
                <input
                  className="input"
                  placeholder="Chennai, Madurai, Coimbatore"
                  value={form.citiesCovered}
                  onChange={(e) => setForm({ ...form, citiesCovered: e.target.value })}
                />
              </div>
              <div className="form-field">
                <label>Contact Name</label>
                <input
                  className="input"
                  value={form.contactName}
                  onChange={(e) => setForm({ ...form, contactName: e.target.value })}
                />
              </div>
              <div className="form-field">
                <label>Contact Phone</label>
                <input
                  className="input"
                  value={form.contactPhone}
                  onChange={(e) => setForm({ ...form, contactPhone: e.target.value })}
                />
              </div>
              <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                <label>Contact Email</label>
                <input
                  type="email"
                  className="input"
                  value={form.contactEmail}
                  onChange={(e) => setForm({ ...form, contactEmail: e.target.value })}
                />
              </div>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Create Vendor'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function NewClientModal({ onClose, onCreated }) {
  const [form, setForm] = useState({
    name: '',
    billingEntity: '',
    brands: '',
    defaultGstPct: '18',
  });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest('/api/dispatch/clients', {
        method: 'POST',
        body: {
          name: form.name,
          billingEntity: form.billingEntity,
          brands: form.brands,
          defaultGstPct: Number(form.defaultGstPct) || 18,
        },
      });
      onCreated();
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
          <h3 className="card-title">Add Client Organization</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Client Display Name *</label>
                <input
                  className="input"
                  placeholder="V-Mart Retail Ltd"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>Default GST (%)</label>
                <input
                  type="number"
                  className="input mono"
                  value={form.defaultGstPct}
                  onChange={(e) => setForm({ ...form, defaultGstPct: e.target.value })}
                />
              </div>
              <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                <label>Registered Legal Billing Entity *</label>
                <input
                  className="input"
                  placeholder="V-Mart Retail Pvt Ltd"
                  value={form.billingEntity}
                  onChange={(e) => setForm({ ...form, billingEntity: e.target.value })}
                  required
                />
              </div>
              <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                <label>Retail Brands (comma-separated)</label>
                <input
                  className="input"
                  placeholder="V-Mart, Unlimited"
                  value={form.brands}
                  onChange={(e) => setForm({ ...form, brands: e.target.value })}
                />
              </div>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Create Client'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
