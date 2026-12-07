import React, { useEffect, useState } from 'react';
import { UserPlus, Trash2, X } from 'lucide-react';
import { apiRequest } from '../api/client.js';

const ROLES = [
  { value: 'admin', label: 'Admin (Full + Values)' },
  { value: 'operations', label: 'Operations / Dispatch (Masked)' },
  { value: 'support', label: 'Support Team (Masked)' },
  { value: 'accounts', label: 'Accounts (Invoicing + Values)' },
  { value: 'management', label: 'Management (Read-Only + Values)' },
];

export function UsersAdmin({ currentUser }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showCreate, setShowCreate] = useState(false);

  async function loadUsers() {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest('/api/users');
      setUsers(res.users || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadUsers();
  }, []);

  async function handleRoleChange(userId, newRole) {
    try {
      await apiRequest(`/api/users/${userId}`, {
        method: 'PATCH',
        body: { role: newRole },
      });
      loadUsers();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleToggleActive(u) {
    try {
      await apiRequest(`/api/users/${u.id}`, {
        method: 'PATCH',
        body: { isActive: !u.is_active },
      });
      loadUsers();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSoftDelete(u) {
    try {
      await apiRequest(`/api/users/${u.id}`, { method: 'DELETE' });
      loadUsers();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Users &amp; Role-Based Access Control</h3>
          <p className="card-subtitle">
            Only @bipolarfactory.com and @gmail.com users can sign in. Role changes and soft-deletes are logged immutably.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setShowCreate(true)}>
          <UserPlus size={15} /> Add User
        </button>
      </div>

      {error && (
        <div style={{ padding: 16 }}>
          <div className="alert-box alert-error">{error}</div>
        </div>
      )}

      {loading ? (
        <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>Loading users...</div>
      ) : (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name &amp; Email</th>
                  <th>Assigned Role</th>
                  <th>Status</th>
                  <th style={{ textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isSelf = u.id === currentUser.id;
                  return (
                    <tr key={u.id}>
                      <td>
                        <div style={{ fontWeight: 700 }}>{u.full_name}</div>
                        <div className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>{u.email}</div>
                      </td>
                      <td>
                        <select
                          className="select"
                          value={u.role}
                          disabled={isSelf}
                          onChange={(e) => handleRoleChange(u.id, e.target.value)}
                        >
                          {ROLES.map((r) => (
                            <option key={r.value} value={r.value}>{r.label}</option>
                          ))}
                        </select>
                      </td>
                      <td>
                        <span className={`badge ${u.is_active ? 'badge-emerald' : 'badge-rose'}`}>
                          {u.is_active ? 'Active' : 'Disabled'}
                        </span>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: 8 }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={isSelf}
                            onClick={() => handleToggleActive(u)}
                          >
                            {u.is_active ? 'Disable' : 'Enable'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger-soft btn-sm"
                            disabled={isSelf}
                            title={isSelf ? 'Cannot delete active admin' : 'Soft-delete user'}
                            onClick={() => handleSoftDelete(u)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="mobile-cards">
            {users.map((u) => {
              const isSelf = u.id === currentUser.id;
              return (
                <div key={u.id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong>{u.full_name}</strong>
                    <span className={`badge ${u.is_active ? 'badge-emerald' : 'badge-rose'}`}>
                      {u.is_active ? 'Active' : 'Disabled'}
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>
                    {u.email}
                  </div>
                  <select
                    className="select"
                    style={{ width: '100%', marginBottom: 8 }}
                    value={u.role}
                    disabled={isSelf}
                    onChange={(e) => handleRoleChange(u.id, e.target.value)}
                  >
                    {ROLES.map((r) => (
                      <option key={r.value} value={r.value}>{r.label}</option>
                    ))}
                  </select>
                </div>
              );
            })}
          </div>
        </>
      )}

      {showCreate && (
        <NewUserModal
          onClose={() => setShowCreate(false)}
          onCreated={() => {
            setShowCreate(false);
            loadUsers();
          }}
        />
      )}
    </div>
  );
}

function NewUserModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ email: '', fullName: '', role: 'operations' });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest('/api/users', { method: 'POST', body: form });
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
          <h3 className="card-title">Create BPF User</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 14 }}>
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-field">
              <label>Full Name *</label>
              <input
                className="input"
                placeholder="Karthik Rao"
                value={form.fullName}
                onChange={(e) => setForm({ ...form, fullName: e.target.value })}
                required
              />
            </div>
            <div className="form-field">
              <label>Email (@bipolarfactory.com or @gmail.com) *</label>
              <input
                type="email"
                className="input"
                placeholder="karthik@bipolarfactory.com or name@gmail.com"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                required
              />
            </div>
            <div className="form-field">
              <label>Role *</label>
              <select
                className="select"
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
              >
                {ROLES.map((r) => (
                  <option key={r.value} value={r.value}>{r.label}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Creating...' : 'Create User'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
