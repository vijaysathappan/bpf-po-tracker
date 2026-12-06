import React, { useEffect, useState } from 'react';
import {
  RefreshCw,
  FileSpreadsheet,
  Link2,
  AlertTriangle,
  CheckCircle2,
  Download,
  Plus,
  X,
  ShieldAlert,
  Mail,
} from 'lucide-react';
import { apiRequest, getStoredToken } from '../api/client.js';
import { SubmissionEmailModal } from './SubmissionEmailModal.jsx';

export function InvoicesBoard({ user }) {
  const [subTab, setSubTab] = useState('matched'); // 'matched' | 'unmatched' | 'ready'
  const [invoices, setInvoices] = useState([]);
  const [readyStores, setReadyStores] = useState([]);
  const [syncStatus, setSyncStatus] = useState(null);
  const [posList, setPosList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [linkTargetInvoice, setLinkTargetInvoice] = useState(null);
  const [emailTargetInvoice, setEmailTargetInvoice] = useState(null);
  const [approvalTargetInvoice, setApprovalTargetInvoice] = useState(null);
  const [paymentTargetInvoice, setPaymentTargetInvoice] = useState(null);
  const [showSandboxModal, setShowSandboxModal] = useState(false);
  const [sandboxPrefill, setSandboxPrefill] = useState(null);

  const canModify = user.role === 'admin' || user.role === 'accounts';

  async function loadAll() {
    setLoading(true);
    setError('');
    try {
      const [invRes, readyRes, syncRes, posRes] = await Promise.all([
        apiRequest('/api/invoices'),
        apiRequest('/api/invoices/ready-to-bill'),
        apiRequest('/api/invoices/sync-status'),
        apiRequest('/api/pos'),
      ]);
      setInvoices(invRes.invoices || []);
      setReadyStores(readyRes.readyStores || []);
      setSyncStatus(syncRes.sync || null);
      setPosList(posRes.pos || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function handleSyncNow() {
    setSyncing(true);
    setError('');
    setNotice('');
    try {
      const res = await apiRequest('/api/invoices/sync', { method: 'POST' });
      const s = res.sync;
      setNotice(`Zoho sync complete (${s.mode}): ${s.processed} processed, ${s.matched} matched, ${s.unmatched} unmatched, ${s.conflicts} conflicts.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  }

  async function handleDownloadPdf(docId, invoiceNo) {
    const token = getStoredToken();
    const res = await fetch(`/api/po-stores/documents/${docId}/download`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${invoiceNo}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleDownloadClaudeCsv() {
    const token = getStoredToken();
    const res = await fetch('/api/claude/po-status.csv', {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'bpf-po-store-status.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  const matchedInvoices = invoices.filter((i) => i.match_status === 'matched');
  const queueInvoices = invoices.filter((i) => i.match_status !== 'matched');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
            <span className="badge" style={{ background: 'rgba(56,189,248,0.28)', color: '#e0f2fe', borderColor: 'rgba(186,230,253,0.3)' }}>
              Zoho Books Integration ({syncStatus?.intervalMinutes ?? 15}m Sync)
            </span>
            <span className="badge" style={{ background: 'rgba(255,255,255,0.16)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}>
              {syncStatus?.mode === 'zoho_oauth_readonly' ? 'Connected to Zoho OAuth' : 'Manual & Zoho Entry Mode'}
            </span>
          </div>
          <h2>Billing, Invoices &amp; Collections</h2>
          <p>
            Invoices sync from Zoho Books automatically, match PO References and Store Codes, prevent double billing, and track client approval through final payment settlement.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {canModify && (
            <>
              <button type="button" className="btn btn-primary" onClick={handleSyncNow} disabled={syncing}>
                <RefreshCw size={15} /> {syncing ? 'Syncing...' : 'Sync Zoho Now'}
              </button>
              <button
                type="button"
                className="btn"
                style={{ background: 'rgba(255,255,255,0.14)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}
                onClick={() => {
                  setSandboxPrefill(null);
                  setShowSandboxModal(true);
                }}
              >
                <Plus size={15} /> Log Zoho Invoice
              </button>
            </>
          )}
          <button
            type="button"
            className="btn"
            style={{ background: 'rgba(255,255,255,0.1)', color: '#fff', borderColor: 'rgba(255,255,255,0.2)' }}
            onClick={handleDownloadClaudeCsv}
          >
            <FileSpreadsheet size={15} /> Export Store CSV
          </button>
        </div>
      </section>

      {error && <div className="alert-box alert-error">{error}</div>}
      {notice && <div className="alert-box alert-info">{notice}</div>}

      <div className="card">
        <div className="card-header">
          <div className="tabs">
            <button type="button" className={`tab-btn ${subTab === 'matched' ? 'active' : ''}`} onClick={() => setSubTab('matched')}>
              <CheckCircle2 size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
              Matched Invoices ({matchedInvoices.length})
            </button>
            <button type="button" className={`tab-btn ${subTab === 'unmatched' ? 'active' : ''}`} onClick={() => setSubTab('unmatched')}>
              <AlertTriangle size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
              Unmatched &amp; Conflicts ({queueInvoices.length})
            </button>
            <button type="button" className={`tab-btn ${subTab === 'ready' ? 'active' : ''}`} onClick={() => setSubTab('ready')}>
              Ready to Invoice ({readyStores.length})
            </button>
          </div>

          {syncStatus?.lastSyncedAt && (
            <div className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Last synced: {syncStatus.lastSyncedAt.slice(0, 19).replace('T', ' ')} UTC
            </div>
          )}
        </div>

        {loading ? (
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading invoices...</div>
        ) : subTab === 'matched' ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Invoice # &amp; Part</th>
                    <th>PO # &amp; Client</th>
                    <th>Billed Stores</th>
                    <th>Taxable / GST / Less Adv</th>
                    <th>Balance Payable</th>
                    <th style={{ textAlign: 'right' }}>PDF</th>
                  </tr>
                </thead>
                <tbody>
                  {matchedInvoices.map((inv) => (
                    <tr key={inv.id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>{inv.invoice_no}</div>
                        <div style={{ display: 'flex', gap: 6, marginTop: 4, alignItems: 'center' }}>
                          <span className="badge badge-indigo">Part {inv.part_no}</span>
                          <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>{inv.invoice_date}</span>
                        </div>
                      </td>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>PO #{inv.po_no}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{inv.client_name} · {inv.brand}</div>
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          {(inv.linked_stores || []).map((st) => (
                            <span key={st.po_store_id} className="badge badge-sky mono">{st.store_code}</span>
                          ))}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        <div>Taxable: ₹{Number(inv.taxable_value).toLocaleString('en-IN')}</div>
                        <div style={{ color: 'var(--text-muted)' }}>
                          GST: ₹{Number(inv.gst_amount).toLocaleString('en-IN')} · Adv: -₹{Number(inv.less_advance).toLocaleString('en-IN')}
                        </div>
                      </td>
                      <td className="mono" style={{ fontWeight: 700 }}>
                        ₹{Number(inv.balance_amount).toLocaleString('en-IN')}
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
                          {inv.submission_date && (
                            <span className="badge badge-sky">Submitted {inv.submission_date}</span>
                          )}
                          {inv.approved_date && (
                            <span className="badge badge-indigo">Approved {inv.approved_date}</span>
                          )}
                          {inv.payment_date && (
                            <span className="badge badge-emerald">
                              Paid ₹{Number(inv.payment_amount || 0).toLocaleString('en-IN')}
                            </span>
                          )}
                        </div>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => setEmailTargetInvoice(inv)}
                          >
                            <Mail size={13} /> {inv.submission_date ? 'Email Packet' : 'Prepare Email'}
                          </button>
                          {canModify && !inv.approved_date && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => setApprovalTargetInvoice(inv)}
                            >
                              Approve
                            </button>
                          )}
                          {canModify && !inv.payment_date && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => setPaymentTargetInvoice(inv)}
                            >
                              Record Payment
                            </button>
                          )}
                          {inv.pdf_document_id && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => handleDownloadPdf(inv.pdf_document_id, inv.invoice_no)}
                            >
                              <Download size={13} /> PDF
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {matchedInvoices.length === 0 && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>
                        No matched Zoho invoices yet. Run "Sync Zoho Now" or simulate a Zoho invoice.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {matchedInvoices.map((inv) => (
                <div key={inv.id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                    <strong className="mono">{inv.invoice_no}</strong>
                    <span className="badge badge-indigo">Part {inv.part_no}</span>
                  </div>
                  <div className="mono" style={{ fontSize: 12 }}>PO #{inv.po_no} · {inv.invoice_date}</div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '8px 0' }}>
                    {(inv.linked_stores || []).map((st) => (
                      <span key={st.po_store_id} className="badge badge-sky mono">{st.store_code}</span>
                    ))}
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <strong className="mono">Bal: ₹{Number(inv.balance_amount).toLocaleString('en-IN')}</strong>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => setEmailTargetInvoice(inv)}
                    >
                      <Mail size={13} /> Email
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : subTab === 'unmatched' ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Invoice # &amp; Date</th>
                    <th>Zoho Reference / Store Codes</th>
                    <th>Issue / Conflict Reason</th>
                    <th>Total</th>
                    <th style={{ textAlign: 'right' }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {queueInvoices.map((inv) => (
                    <tr key={inv.id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>{inv.invoice_no}</div>
                        <div className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>{inv.invoice_date}</div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        <div>Ref (PO): {inv.reference_number || '—'}</div>
                        <div style={{ color: 'var(--text-muted)' }}>Stores: {inv.raw_store_codes || '—'}</div>
                      </td>
                      <td>
                        <span className={`badge ${inv.match_status === 'conflict' ? 'badge-rose' : 'badge-amber'}`}>
                          {inv.match_status}
                        </span>
                        <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>{inv.conflict_reason}</div>
                      </td>
                      <td className="mono">₹{Number(inv.total_amount).toLocaleString('en-IN')}</td>
                      <td style={{ textAlign: 'right' }}>
                        {canModify && (
                          <button type="button" className="btn btn-primary btn-sm" onClick={() => setLinkTargetInvoice(inv)}>
                            <Link2 size={13} /> Manual Link
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {queueInvoices.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>
                        Unmatched &amp; conflicts queue is clean.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {queueInvoices.map((inv) => (
                <div key={inv.id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong className="mono">{inv.invoice_no}</strong>
                    <span className={`badge ${inv.match_status === 'conflict' ? 'badge-rose' : 'badge-amber'}`}>
                      {inv.match_status}
                    </span>
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 8 }}>{inv.conflict_reason}</div>
                  {canModify && (
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => setLinkTargetInvoice(inv)}>
                      <Link2 size={13} /> Manual Link
                    </button>
                  )}
                </div>
              ))}
            </div>
          </>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PO # &amp; Brand</th>
                    <th>Live Store</th>
                    <th>Signed / Live Dates</th>
                    <th>Store Value / Advance</th>
                    <th style={{ textAlign: 'right' }}>Billing Action</th>
                  </tr>
                </thead>
                <tbody>
                  {readyStores.map((st) => (
                    <tr key={st.po_store_id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>PO #{st.po_no}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{st.client_name} · {st.brand}</div>
                      </td>
                      <td>
                        <div className="mono" style={{ fontWeight: 700 }}>{st.store_code}</div>
                        <div style={{ fontSize: 12 }}>{st.store_name} ({st.city})</div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        <div>Signed: {st.stage_6_report_signed_date}</div>
                        <div>Live: {st.stage_7_live_date}</div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        <div>Val: ₹{Number(st.store_value).toLocaleString('en-IN')}</div>
                        <div style={{ color: 'var(--text-muted)' }}>Adv: ₹{Number(st.advance_allocated).toLocaleString('en-IN')}</div>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        {canModify && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              setSandboxPrefill(st);
                              setShowSandboxModal(true);
                            }}
                          >
                            Record Zoho Invoice
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {readyStores.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>
                        No live, un-invoiced stores with both a signed report and welcome mail right now.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-cards">
              {readyStores.map((st) => (
                <div key={st.po_store_id} className="mobile-record-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong className="mono">PO #{st.po_no} · {st.store_code}</strong>
                    <span className="badge badge-emerald">Ready</span>
                  </div>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>{st.store_name}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                    Signed: {st.stage_6_report_signed_date} · Live: {st.stage_7_live_date}
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {linkTargetInvoice && (
        <ManualLinkModal
          invoice={linkTargetInvoice}
          posList={posList}
          user={user}
          onClose={() => setLinkTargetInvoice(null)}
          onLinked={() => {
            setLinkTargetInvoice(null);
            setNotice('Invoice manually linked and PO status updated.');
            loadAll();
          }}
        />
      )}

      {emailTargetInvoice && (
        <SubmissionEmailModal
          invoice={emailTargetInvoice}
          user={user}
          onClose={() => setEmailTargetInvoice(null)}
          onSubmitted={() => {
            setEmailTargetInvoice(null);
            setNotice('Invoice submission logged and stores moved to Submitted.');
            loadAll();
          }}
        />
      )}

      {approvalTargetInvoice && (
        <ApprovalModal
          invoice={approvalTargetInvoice}
          onClose={() => setApprovalTargetInvoice(null)}
          onSaved={() => {
            setApprovalTargetInvoice(null);
            setNotice('Client approval recorded cleanly.');
            loadAll();
          }}
        />
      )}

      {paymentTargetInvoice && (
        <PaymentModal
          invoice={paymentTargetInvoice}
          onClose={() => setPaymentTargetInvoice(null)}
          onSaved={() => {
            setPaymentTargetInvoice(null);
            setNotice('Payment settlement recorded and PO status updated.');
            loadAll();
          }}
        />
      )}

      {showSandboxModal && (
        <SandboxZohoModal
          prefill={sandboxPrefill}
          onClose={() => setShowSandboxModal(false)}
          onSynced={(summary) => {
            setShowSandboxModal(false);
            setNotice(`Synced Zoho invoice entry: ${summary.matched} matched, ${summary.unmatched} unmatched, ${summary.conflicts} conflicts.`);
            loadAll();
          }}
        />
      )}
    </div>
  );
}

function ManualLinkModal({ invoice, posList, user, onClose, onLinked }) {
  const [selectedPoId, setSelectedPoId] = useState(invoice.po_id ? String(invoice.po_id) : (posList[0]?.id ? String(posList[0].id) : ''));
  const [poStores, setPoStores] = useState([]);
  const [selectedStoreIds, setSelectedStoreIds] = useState([]);
  const [overrideReason, setOverrideReason] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!selectedPoId) return;
    apiRequest(`/api/pos/${selectedPoId}`).then((res) => {
      setPoStores(res.stores || []);
      setSelectedStoreIds([]);
    });
  }, [selectedPoId]);

  function toggleStore(id) {
    setSelectedStoreIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  const needsOverride = selectedStoreIds.some((id) => {
    const st = poStores.find((s) => s.id === id);
    return st && (!st.stage_6_report_signed_date || !st.stage_7_live_date);
  });

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest(`/api/invoices/${invoice.id}/link`, {
        method: 'POST',
        body: {
          poId: Number(selectedPoId),
          poStoreIds: selectedStoreIds,
          overrideReason,
        },
      });
      onLinked();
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
            <h3 className="card-title">Manual Link Invoice {invoice.invoice_no}</h3>
            <p className="card-subtitle">Already-invoiced stores are blocked to prevent double billing</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 14 }}>
            {error && <div className="alert-box alert-error">{error}</div>}

            <div className="form-field">
              <label>Target Purchase Order *</label>
              <select className="select" value={selectedPoId} onChange={(e) => setSelectedPoId(e.target.value)} required>
                {posList.map((p) => (
                  <option key={p.id} value={p.id}>PO #{p.po_no} — {p.client_name} ({p.brand})</option>
                ))}
              </select>
            </div>

            <div className="form-field">
              <label>Select Un-Invoiced Stores *</label>
              <div style={{ maxHeight: 200, overflowY: 'auto', border: '1px solid var(--border-light)', borderRadius: 10, padding: 8, display: 'grid', gap: 6 }}>
                {poStores.map((st) => {
                  const disabled = st.is_invoiced === 1;
                  const missingGate = !st.stage_6_report_signed_date || !st.stage_7_live_date;
                  return (
                    <label
                      key={st.id}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '7px 10px',
                        borderRadius: 8,
                        background: disabled ? '#f1f5f9' : 'var(--bg-subtle)',
                        opacity: disabled ? 0.6 : 1,
                        fontSize: 13,
                        cursor: disabled ? 'not-allowed' : 'pointer',
                      }}
                    >
                      <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <input
                          type="checkbox"
                          disabled={disabled}
                          checked={selectedStoreIds.includes(st.id)}
                          onChange={() => toggleStore(st.id)}
                        />
                        <span className="mono" style={{ fontWeight: 700 }}>{st.store_code}</span>
                        <span>{st.store_name}</span>
                      </span>
                      {disabled ? (
                        <span className="badge badge-emerald">Already Invoiced</span>
                      ) : missingGate ? (
                        <span className="badge badge-amber">Missing Report/Live</span>
                      ) : (
                        <span className="badge badge-sky">Eligible</span>
                      )}
                    </label>
                  );
                })}
              </div>
            </div>

            {needsOverride && (
              <div className="alert-box alert-info">
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontWeight: 700, marginBottom: 6 }}>
                  <ShieldAlert size={15} /> Stage 6/7 Gate Notice
                </div>
                {user.role === 'admin' ? (
                  <div className="form-field">
                    <label>Admin Override Reason *</label>
                    <input
                      className="input"
                      placeholder="Approved by management prior to report upload"
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      required
                    />
                  </div>
                ) : (
                  <div>Only an Admin can override a missing signed installation report or welcome mail.</div>
                )}
              </div>
            )}
          </div>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving || selectedStoreIds.length === 0}>
              {saving ? 'Linking...' : 'Link Invoice'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function SandboxZohoModal({ prefill, onClose, onSynced }) {
  const today = new Date().toISOString().slice(0, 10);
  const taxable = prefill ? Number(prefill.store_value || 100000) : 100000;
  const gst = Math.round(taxable * 0.18);
  const adv = prefill ? Number(prefill.advance_allocated || 50000) : 50000;

  const [form, setForm] = useState({
    zohoInvoiceId: `ZOHO-${Date.now()}`,
    invoiceNo: `MAX-OT-TS-${String(Math.floor(Math.random() * 900) + 100)}`,
    invoiceDate: today,
    referenceNumber: prefill?.po_no || '',
    rawStoreCodes: prefill?.store_code || '',
    taxableValue: String(taxable),
    discount: '0',
    gstAmount: String(gst),
    totalAmount: String(taxable + gst),
    lessAdvance: String(adv),
    balanceAmount: String(taxable + gst - adv),
  });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const res = await apiRequest('/api/invoices/sandbox-push', {
        method: 'POST',
        body: {
          ...form,
          taxableValue: Number(form.taxableValue) || 0,
          discount: Number(form.discount) || 0,
          gstAmount: Number(form.gstAmount) || 0,
          totalAmount: Number(form.totalAmount) || 0,
          lessAdvance: Number(form.lessAdvance) || 0,
          balanceAmount: Number(form.balanceAmount) || 0,
        },
      });
      onSynced(res.sync);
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
            <h3 className="card-title">Log Zoho Books Invoice Entry</h3>
            <p className="card-subtitle">Matches PO reference and stores against live billing eligibility rules</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Invoice No *</label>
                <input className="input mono" value={form.invoiceNo} onChange={(e) => setForm({ ...form, invoiceNo: e.target.value })} required />
              </div>
              <div className="form-field">
                <label>Invoice Date *</label>
                <input type="date" className="input" value={form.invoiceDate} onChange={(e) => setForm({ ...form, invoiceDate: e.target.value })} required />
              </div>
              <div className="form-field">
                <label>Reference Number (PO No.)</label>
                <input className="input mono" placeholder="100120" value={form.referenceNumber} onChange={(e) => setForm({ ...form, referenceNumber: e.target.value })} />
              </div>
              <div className="form-field">
                <label>Store Code(s) Custom Field</label>
                <input className="input mono" placeholder="5678, 1234" value={form.rawStoreCodes} onChange={(e) => setForm({ ...form, rawStoreCodes: e.target.value })} />
              </div>
              <div className="form-field">
                <label>Taxable Value</label>
                <input type="number" className="input mono" value={form.taxableValue} onChange={(e) => setForm({ ...form, taxableValue: e.target.value })} />
              </div>
              <div className="form-field">
                <label>GST Amount</label>
                <input type="number" className="input mono" value={form.gstAmount} onChange={(e) => setForm({ ...form, gstAmount: e.target.value })} />
              </div>
              <div className="form-field">
                <label>Less Advance</label>
                <input type="number" className="input mono" value={form.lessAdvance} onChange={(e) => setForm({ ...form, lessAdvance: e.target.value })} />
              </div>
              <div className="form-field">
                <label>Balance Payable</label>
                <input type="number" className="input mono" value={form.balanceAmount} onChange={(e) => setForm({ ...form, balanceAmount: e.target.value })} />
              </div>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Syncing...' : 'Sync Into Tracker'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function ApprovalModal({ invoice, onClose, onSaved }) {
  const [form, setForm] = useState({
    approvedDate: new Date().toISOString().slice(0, 10),
    approvalNotes: '',
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest(`/api/invoices/${invoice.id}/approve`, {
        method: 'POST',
        body: form,
      });
      onSaved();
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
            <h3 className="card-title">Record Client Approval · {invoice.invoice_no}</h3>
            <p className="card-subtitle">Advances linked stores to Stage 10 (Client Approved)</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 12 }}>
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-field">
              <label>Client Approval Date *</label>
              <input
                type="date"
                className="input"
                value={form.approvedDate}
                onChange={(e) => setForm({ ...form, approvedDate: e.target.value })}
                required
              />
            </div>
            <div className="form-field">
              <label>Approval Reference / Remarks</label>
              <input
                className="input"
                placeholder="Approved by Finance Desk via email"
                value={form.approvalNotes}
                onChange={(e) => setForm({ ...form, approvalNotes: e.target.value })}
              />
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Recording...' : 'Confirm Approval'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function PaymentModal({ invoice, onClose, onSaved }) {
  const remaining = Math.max(0, Number(invoice.balance_amount || invoice.total_amount || 0) - Number(invoice.payment_amount || 0));
  const [form, setForm] = useState({
    paymentDate: new Date().toISOString().slice(0, 10),
    paymentAmount: String(remaining || invoice.balance_amount || invoice.total_amount || 0),
    paymentRef: '',
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await apiRequest(`/api/invoices/${invoice.id}/payment`, {
        method: 'POST',
        body: {
          paymentDate: form.paymentDate,
          paymentAmount: Number(form.paymentAmount) || 0,
          paymentRef: form.paymentRef,
        },
      });
      onSaved();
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
            <h3 className="card-title">Record Payment Settlement · {invoice.invoice_no}</h3>
            <p className="card-subtitle">Marks stores Stage 11 (Payment Received) and closes fully settled POs</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 12 }}>
            {error && <div className="alert-box alert-error">{error}</div>}
            <div className="form-grid">
              <div className="form-field">
                <label>Payment Date *</label>
                <input
                  type="date"
                  className="input"
                  value={form.paymentDate}
                  onChange={(e) => setForm({ ...form, paymentDate: e.target.value })}
                  required
                />
              </div>
              <div className="form-field">
                <label>Amount Received (INR) *</label>
                <input
                  type="number"
                  step="0.01"
                  className="input mono"
                  value={form.paymentAmount}
                  onChange={(e) => setForm({ ...form, paymentAmount: e.target.value })}
                  required
                />
              </div>
            </div>
            <div className="form-field">
              <label>UTR / NEFT / RTGS Reference</label>
              <input
                className="input mono"
                placeholder="HDFCN26119002411"
                value={form.paymentRef}
                onChange={(e) => setForm({ ...form, paymentRef: e.target.value })}
              />
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Recording...' : 'Confirm Settlement'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
