import React, { useEffect, useState } from 'react';
import { X, Copy, Download, Send, CheckCircle2, FileText, Mail } from 'lucide-react';
import { apiRequest, getStoredToken } from '../api/client.js';

export function SubmissionEmailModal({ invoice, user, onClose, onSubmitted }) {
  const [draft, setDraft] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [submitForm, setSubmitForm] = useState({
    submissionDate: invoice.submission_date || new Date().toISOString().slice(0, 10),
    recipients: invoice.submission_recipients || '',
    gmailThreadLink: invoice.gmail_thread_link || '',
  });

  useEffect(() => {
    let active = true;
    setLoading(true);
    apiRequest(`/api/invoices/${invoice.id}/submission-draft`)
      .then((res) => {
        if (!active) return;
        setDraft(res.draft);
        if (!invoice.submission_recipients) {
          setSubmitForm((f) => ({
            ...f,
            recipients: [...(res.draft.to || []), ...(res.draft.cc || [])].join(', '),
          }));
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [invoice.id]);

  async function downloadFile(url, fileName) {
    const token = getStoredToken();
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) {
      const errJson = await res.json().catch(() => ({}));
      setError(errJson.error || 'Download failed.');
      return;
    }
    const blob = await res.blob();
    const objectUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objectUrl;
    a.download = fileName;
    a.click();
    URL.revokeObjectURL(objectUrl);
  }

  function copyText(text, label) {
    navigator.clipboard?.writeText(text).catch(() => {});
    setCopied(label);
    setTimeout(() => setCopied(''), 2000);
  }

  async function handleRecordSubmission(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await apiRequest(`/api/invoices/${invoice.id}/submit`, {
        method: 'POST',
        body: submitForm,
      });
      onSubmitted();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const canModify = user.role === 'admin' || user.role === 'accounts';

  return (
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 960 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title">Invoice Submission Email Package</h3>
            <p className="card-subtitle">
              {draft ? `${draft.templateName} · PO #${draft.poNo} · ${draft.invoiceNo}` : 'Generating draft...'}
            </p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {error && <div className="alert-box alert-error">{error}</div>}
          {copied && <div className="alert-box alert-info">Copied {copied} to clipboard.</div>}

          {loading ? (
            <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>Building email draft...</div>
          ) : draft ? (
            <>
              <div style={{ display: 'grid', gap: 8, minWidth: 0, padding: 14, borderRadius: 12, background: 'var(--bg-subtle)', border: '1px solid var(--border-light)', fontSize: 13 }}>
                <div style={{ overflowWrap: 'anywhere' }}><strong>From:</strong> <span className="mono">{draft.from}</span></div>
                <div style={{ overflowWrap: 'anywhere' }}><strong>To:</strong> <span className="mono">{(draft.to || []).join(', ') || '—'}</span></div>
                <div style={{ overflowWrap: 'anywhere' }}><strong>CC:</strong> <span className="mono" style={{ fontSize: 12 }}>{(draft.cc || []).join(', ') || '—'}</span></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                  <div style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                    <strong>Subject:</strong> <span className="mono">{draft.subject}</span>
                  </div>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => copyText(draft.subject, 'subject')}>
                    <Copy size={13} /> Copy Subject
                  </button>
                </div>
              </div>

              <div style={{ padding: 14, minWidth: 0, width: '100%', borderRadius: 12, border: '1px solid var(--border-light)', background: '#fff', fontSize: 13 }}>
                <p style={{ margin: '0 0 8px' }}>{draft.greeting}</p>
                <p style={{ margin: '0 0 14px' }}>{draft.body}</p>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
                  <strong style={{ fontSize: 12, color: 'var(--text-muted)' }}>FULL-PO SUMMARY TABLE ({draft.tableRows.length} STORES)</strong>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => copyText(draft.htmlBody, 'HTML body')}>
                    <Copy size={13} /> Copy HTML Body
                  </button>
                </div>

                <div style={{ width: '100%', maxWidth: '100%', overflowX: 'auto', border: '1px solid var(--border-light)', borderRadius: 10 }}>
                  <table className="data-table" style={{ fontSize: 11 }}>
                    <thead>
                      <tr>
                        {draft.columns.map((c) => (
                          <th key={c} style={{ padding: '8px 10px' }}>{c}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {draft.tableRows.map((r) => (
                        <tr key={r.sNo} style={r._isCurrentInvoice ? { background: '#e0f2fe', fontWeight: 600 } : undefined}>
                          <td className="mono">{r.sNo}</td>
                          <td className="mono">{r.poNo}</td>
                          <td>{r.franchise}</td>
                          <td className="mono">{r.advanceRecd}</td>
                          <td className="mono">{r.storeCode}</td>
                          <td>{r.liveStatus}</td>
                          <td>{r.region}</td>
                          <td>{r.storeName}</td>
                          <td>{r.city}</td>
                          <td className="mono">{r.noOfStores}</td>
                          <td className="mono">{r.invNo}</td>
                          <td className="mono">{r.date}</td>
                          <td className="mono">{r.invValueWithoutGst}</td>
                          <td className="mono">{r.gst}</td>
                          <td className="mono">{r.totInvValue}</td>
                          <td className="mono">{r.lessAdvance}</td>
                          <td className="mono">{r.balanceInvValue}</td>
                          <td>{r.remarks}</td>
                        </tr>
                      ))}
                      <tr style={{ fontWeight: 700, background: 'var(--bg-subtle)' }}>
                        <td colSpan={7}></td>
                        <td>Total</td>
                        <td></td>
                        <td className="mono">{draft.totalsRow.noOfStores}</td>
                        <td colSpan={2}></td>
                        <td className="mono">{draft.totalsRow.invValueWithoutGst}</td>
                        <td className="mono">{draft.totalsRow.gst}</td>
                        <td className="mono">{draft.totalsRow.totInvValue}</td>
                        <td className="mono">{draft.totalsRow.lessAdvance}</td>
                        <td className="mono">{draft.totalsRow.balanceInvValue}</td>
                        <td></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', padding: 14, borderRadius: 12, background: 'var(--bg-subtle)', border: '1px solid var(--border-light)' }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => downloadFile(`/api/invoices/${invoice.id}/merged-pdf`, draft.attachments.mergedPdfFileName)}
                >
                  <FileText size={14} /> Download {draft.attachments.mergedPdfFileName}
                </button>

                {canModify && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => downloadFile(`/api/invoices/${invoice.id}/email-draft.eml`, `${draft.invoiceNo}-submission-draft.eml`)}
                  >
                    <Mail size={14} /> Download Full .eml Draft
                  </button>
                )}

                {draft.attachments.welcomeEmls.map((eml) => (
                  <button
                    key={eml.id}
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => downloadFile(`/api/po-stores/documents/${eml.id}/download`, eml.expectedFileName)}
                  >
                    <Download size={14} /> {eml.store_code} Welcome .eml
                  </button>
                ))}
              </div>

              {canModify && (
                <form
                  onSubmit={handleRecordSubmission}
                  style={{ padding: 14, borderRadius: 12, border: '1px solid var(--border-light)', background: '#fff', display: 'grid', gap: 12 }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: 13 }}>Record Stage 9 Submission (After Sending in Gmail)</strong>
                    {invoice.submission_date && (
                      <span className="badge badge-emerald">
                        <CheckCircle2 size={13} /> Submitted {invoice.submission_date}
                      </span>
                    )}
                  </div>
                  <div className="form-grid">
                    <div className="form-field">
                      <label>Submitted Date *</label>
                      <input
                        type="date"
                        className="input"
                        value={submitForm.submissionDate}
                        onChange={(e) => setSubmitForm({ ...submitForm, submissionDate: e.target.value })}
                        required
                      />
                    </div>
                    <div className="form-field">
                      <label>Gmail Thread Link</label>
                      <input
                        type="url"
                        className="input"
                        placeholder="https://mail.google.com/mail/u/0/#sent/..."
                        value={submitForm.gmailThreadLink}
                        onChange={(e) => setSubmitForm({ ...submitForm, gmailThreadLink: e.target.value })}
                      />
                    </div>
                  </div>
                  <div className="form-field">
                    <label>Recipients (To / CC)</label>
                    <input
                      className="input"
                      value={submitForm.recipients}
                      onChange={(e) => setSubmitForm({ ...submitForm, recipients: e.target.value })}
                    />
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button type="submit" className="btn btn-primary" disabled={submitting}>
                      <Send size={14} /> {submitting ? 'Saving...' : invoice.submission_date ? 'Update Submission Record' : 'Mark Invoice Submitted (Stage 9)'}
                    </button>
                  </div>
                </form>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
