import React, { useState } from 'react';
import { X } from 'lucide-react';
import { apiRequest } from '../api/client.js';

export function TemplateEditorModal({ template = null, clients = [], onClose, onSaved }) {
  const isEdit = Boolean(template);
  const [form, setForm] = useState({
    clientId: template?.client_id || clients[0]?.id || '',
    templateName: template?.template_name || '',
    senderMailbox: template?.sender_mailbox || 'accounts@bipolarfactory.com',
    subjectPattern: template?.subject_pattern || 'Invoice Submission : <{State}>/Bipolar_Factory/<{PO No}>/<{Invoice No}>{Part Suffix}',
    toRulesText: JSON.stringify(template?.to_rules || { default: ['projects@client-dummy.example'] }, null, 2),
    ccListText: (template?.cc_list || []).join(', '),
    greetingText: template?.greeting_text || 'Hi {To first name},',
    bodyText: template?.body_text || 'Please find the relevant details and invoice attached and approve them for payment.',
    currentInvoiceRemark: template?.current_invoice_remark || 'Submitted for current billing',
  });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      let parsedToRules;
      try {
        parsedToRules = JSON.parse(form.toRulesText);
      } catch {
        throw new Error('To Rules must be valid JSON mapping state/region codes to email arrays.');
      }
      const ccList = form.ccListText.split(',').map((s) => s.trim()).filter(Boolean);

      const payload = {
        clientId: Number(form.clientId),
        templateName: form.templateName,
        senderMailbox: form.senderMailbox,
        subjectPattern: form.subjectPattern,
        toRules: parsedToRules,
        ccList,
        greetingText: form.greetingText,
        bodyText: form.bodyText,
        currentInvoiceRemark: form.currentInvoiceRemark,
      };

      if (isEdit) {
        await apiRequest(`/api/templates/${template.id}`, { method: 'PATCH', body: payload });
      } else {
        await apiRequest('/api/templates', { method: 'POST', body: payload });
      }
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 680 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title">{isEdit ? 'Edit Client Email Template' : 'Create Client Email Template'}</h3>
            <p className="card-subtitle">Configure patterns, recipients, and remarks without code changes</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 12 }}>
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Template Name *</label>
                <input className="input" value={form.templateName} onChange={(e) => setForm({ ...form, templateName: e.target.value })} required />
              </div>
              <div className="form-field">
                <label>Client *</label>
                <select className="select" value={form.clientId} onChange={(e) => setForm({ ...form, clientId: e.target.value })} disabled={isEdit}>
                  {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
              <div className="form-field">
                <label>Sender Mailbox *</label>
                <input className="input mono" value={form.senderMailbox} onChange={(e) => setForm({ ...form, senderMailbox: e.target.value })} required />
              </div>
              <div className="form-field">
                <label>Current Invoice Row Remark *</label>
                <input className="input" value={form.currentInvoiceRemark} onChange={(e) => setForm({ ...form, currentInvoiceRemark: e.target.value })} required />
              </div>
            </div>

            <div className="form-field">
              <label>Subject Pattern *</label>
              <input className="input mono" value={form.subjectPattern} onChange={(e) => setForm({ ...form, subjectPattern: e.target.value })} required />
            </div>

            <div className="form-field">
              <label>State/Region To Rules (JSON) *</label>
              <textarea
                className="input mono"
                style={{ height: 90, padding: 8, fontSize: 12 }}
                value={form.toRulesText}
                onChange={(e) => setForm({ ...form, toRulesText: e.target.value })}
              />
            </div>

            <div className="form-field">
              <label>CC List (comma-separated)</label>
              <input className="input mono" value={form.ccListText} onChange={(e) => setForm({ ...form, ccListText: e.target.value })} />
            </div>

            <div className="form-grid">
              <div className="form-field">
                <label>Greeting</label>
                <input className="input" value={form.greetingText} onChange={(e) => setForm({ ...form, greetingText: e.target.value })} />
              </div>
              <div className="form-field">
                <label>Body Text</label>
                <input className="input" value={form.bodyText} onChange={(e) => setForm({ ...form, bodyText: e.target.value })} />
              </div>
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Save Template'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
