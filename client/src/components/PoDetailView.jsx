import React, { useEffect, useState } from 'react';
import { ArrowLeft, FileText, Lock, Store, Eye } from 'lucide-react';
import { apiRequest } from '../api/client.js';
import { StoreTimelineView } from './StoreTimelineView.jsx';

const STAGE_NAMES = {
  1: 'PO Received',
  2: 'Dispatched',
  3: 'Delivered',
  4: 'Install Assigned',
  5: 'Installed',
  6: 'Report Signed',
  7: 'Onboarded / Live',
  8: 'Invoice Raised',
  9: 'Invoice Submitted',
  10: 'Client Approved',
  11: 'Payment Received',
};

export function PoDetailView({ poId, user, onBack }) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedPoStoreId, setSelectedPoStoreId] = useState(null);

  async function loadDetail() {
    setLoading(true);
    try {
      const res = await apiRequest(`/api/pos/${poId}`);
      setDetail(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDetail();
  }, [poId]);

  if (selectedPoStoreId) {
    return (
      <StoreTimelineView
        poStoreId={selectedPoStoreId}
        user={user}
        onBack={() => {
          setSelectedPoStoreId(null);
          loadDetail();
        }}
      />
    );
  }

  if (loading) return <div className="card card-padded">Loading PO detail...</div>;
  if (error) return <div className="alert-box alert-error">{error}</div>;
  if (!detail) return null;

  const { po, lineItems, stores, documents } = detail;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          <ArrowLeft size={15} /> Back to Purchase Orders
        </button>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span className="badge badge-indigo">Source: {po.source_type.toUpperCase()}</span>
          <span className={`badge ${po.status === 'fully_billed' ? 'badge-emerald' : po.status === 'partially_billed' ? 'badge-amber' : 'badge-sky'}`}>
            {po.status.replace('_', ' ')}
          </span>
        </div>
      </div>

      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 4 }}>
            {po.client_name} · {po.brand}
          </div>
          <h2 className="mono">PO #{po.po_no}</h2>
          <p>
            PO Date: {po.po_date} · Received: {po.po_received_date} · {po.total_stores} store(s) tracked
          </p>
        </div>

        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          <div style={{ background: 'rgba(255,255,255,0.1)', padding: '12px 16px', borderRadius: 12 }}>
            <div style={{ fontSize: 11, color: '#cbd5e1' }}>Taxable / Grand Total</div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 800 }}>
              {po.total_value === null
                ? 'Masked'
                : `₹${Number(po.total_value).toLocaleString('en-IN')}${po.grand_total_value > po.total_value ? ` / ₹${Number(po.grand_total_value).toLocaleString('en-IN')}` : ''}`}
            </div>
          </div>
          <div style={{ background: 'rgba(255,255,255,0.1)', padding: '12px 16px', borderRadius: 12 }}>
            <div style={{ fontSize: 11, color: '#cbd5e1' }}>Live / Invoiced</div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 800 }}>
              {po.live_stores} / {po.invoiced_stores} of {po.total_stores}
            </div>
          </div>
        </div>
      </section>

      {(po.order_type || po.payment_terms || po.buyer_name || po.subject || po.ticket_no || po.quote_ref || po.delivery_date || po.delivery_gstin) && (
        <section className="card card-padded" style={{ padding: '14px 20px' }}>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 12.5 }}>
            {po.order_type && <div><strong>Order Type:</strong> <span className="badge badge-indigo">{po.order_type}</span></div>}
            {po.payment_terms && <div><strong>Payment Terms:</strong> <span className="mono">{po.payment_terms}</span></div>}
            {po.delivery_date && <div><strong>Delivery Target:</strong> <span className="mono">{po.delivery_date}</span></div>}
            {po.buyer_name && <div><strong>Buyer:</strong> {po.buyer_name}</div>}
            {po.ticket_no && <div><strong>Ticket:</strong> <span className="mono">{po.ticket_no}</span></div>}
            {po.quote_ref && <div><strong>Quote Ref:</strong> <span className="mono">{po.quote_ref}</span></div>}
            {po.delivery_gstin && <div><strong>Delivery GSTIN:</strong> <span className="mono">{po.delivery_gstin}</span></div>}
            {po.subject && <div style={{ width: '100%', color: 'var(--text-secondary)' }}><strong>Subject:</strong> {po.subject}</div>}
          </div>
        </section>
      )}

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <h3 className="card-title">PO Line Items ({lineItems.length})</h3>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>HSN / Code</th>
                  <th>Item</th>
                  <th>Qty</th>
                  <th>Rate</th>
                  <th>Taxable / Total</th>
                </tr>
              </thead>
              <tbody>
                {lineItems.map((li) => (
                  <tr key={li.id}>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {li.hsn_code || '—'}
                      {li.item_code ? <div style={{ color: 'var(--text-muted)' }}>{li.item_code}</div> : null}
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{li.item_name}</div>
                      {li.detailed_text ? <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{li.detailed_text}</div> : null}
                    </td>
                    <td className="mono">{li.qty} {li.uom || 'EA'}</td>
                    <td className="mono">
                      {li.unit_rate === null ? (
                        <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                      ) : (
                        `₹${Number(li.unit_rate).toLocaleString('en-IN')}`
                      )}
                    </td>
                    <td className="mono">
                      {li.taxable_value === null ? (
                        <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                      ) : (
                        <div>
                          <div>₹{Number(li.taxable_value).toLocaleString('en-IN')}</div>
                          {li.total_value > li.taxable_value && (
                            <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                              Incl. {li.gst_pct}% GST: ₹{Number(li.total_value).toLocaleString('en-IN')}
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mobile-cards">
            {lineItems.map((li) => (
              <div key={li.id} className="mobile-record-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <strong style={{ fontSize: 13 }}>{li.item_name}</strong>
                  <span className="badge badge-slate">Qty: {li.qty}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginTop: 6 }}>
                  <span style={{ color: 'var(--text-muted)' }}>
                    Rate:{' '}
                    {li.unit_rate === null ? 'Masked' : `₹${Number(li.unit_rate).toLocaleString('en-IN')}`}
                  </span>
                  <strong className="mono">
                    {li.taxable_value === null ? (
                      <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                    ) : (
                      `₹${Number(li.taxable_value).toLocaleString('en-IN')}`
                    )}
                  </strong>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <h3 className="card-title">Attached PO Documents ({documents.length})</h3>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 10 }}>
            {documents.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No PDF attached (created via CSV or manual intake).</div>
            ) : (
              documents.map((d) => (
                <div
                  key={d.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: 12,
                    borderRadius: 10,
                    border: '1px solid var(--border-light)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <FileText size={18} style={{ color: 'var(--accent-indigo)' }} />
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{d.file_name}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>Uploaded {d.uploaded_at}</div>
                    </div>
                  </div>
                  <span className="badge badge-indigo">{d.doc_type}</span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">
              <Store size={16} style={{ marginRight: 8, verticalAlign: '-2px' }} />
              PO-Stores Lifecycle Matrix ({stores.length})
            </h3>
            <p className="card-subtitle">Each row is independently tracked across all 11 lifecycle stages</p>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Store Code &amp; Name</th>
                <th>Location</th>
                <th>Current Stage</th>
                <th>PO Received</th>
                <th>Store Value</th>
                <th>Billing Status</th>
                <th style={{ textAlign: 'right' }}>Timeline</th>
              </tr>
            </thead>
            <tbody>
              {stores.map((st) => (
                <tr key={st.id}>
                  <td>
                    <div className="mono" style={{ fontWeight: 700 }}>{st.store_code}</div>
                    <div style={{ fontSize: 12 }}>{st.store_name}</div>
                  </td>
                  <td>{st.city}, {st.state} ({st.region})</td>
                  <td>
                    <span className="badge badge-indigo">
                      Stage {st.current_stage}: {STAGE_NAMES[st.current_stage]}
                    </span>
                    {st.is_on_hold ? <span className="badge badge-rose" style={{ marginLeft: 6 }}>On Hold</span> : null}
                  </td>
                  <td className="mono" style={{ fontSize: 12 }}>{st.stage_1_po_received_date}</td>
                  <td className="mono">
                    {st.store_value === null ? (
                      <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                    ) : (
                      `₹${Number(st.store_value).toLocaleString('en-IN')}`
                    )}
                  </td>
                  <td>
                    <span className={`badge ${st.is_invoiced ? 'badge-emerald' : 'badge-slate'}`}>
                      {st.is_invoiced ? 'Invoiced' : 'Un-invoiced'}
                    </span>
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => setSelectedPoStoreId(st.id)}>
                      <Eye size={13} /> Open Timeline
                    </button>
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
                <strong className="mono">{st.store_code}</strong>
                <span className="badge badge-indigo">Stage {st.current_stage}</span>
              </div>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{st.store_name}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{st.city}, {st.state} ({st.region})</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 8, fontSize: 12 }}>
                <span>{STAGE_NAMES[st.current_stage]}</span>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => setSelectedPoStoreId(st.id)}>
                  Timeline
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
