import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  PauseCircle,
  PlayCircle,
  Truck,
  Wrench,
  CheckCircle2,
  FileCheck,
  Mail,
  Download,
  RefreshCw,
  Lock,
} from 'lucide-react';
import { apiRequest, getStoredToken } from '../api/client.js';
import { StageActionModal } from './StageActionModals.jsx';

const STAGES = [
  { num: 1, label: 'PO Received', field: 'stage_1_po_received_date' },
  { num: 2, label: 'Dispatched', field: 'stage_2_dispatched_date' },
  { num: 3, label: 'Delivered', field: 'stage_3_delivered_date' },
  { num: 4, label: 'Assigned', field: 'stage_4_assigned_date' },
  { num: 5, label: 'Installed', field: 'stage_5_installed_date' },
  { num: 6, label: 'Report Signed', field: 'stage_6_report_signed_date' },
  { num: 7, label: 'Live', field: 'stage_7_live_date' },
  { num: 8, label: 'Invoiced', field: 'stage_8_invoice_raised_date' },
  { num: 9, label: 'Submitted', field: 'stage_9_submitted_date' },
  { num: 10, label: 'Approved', field: 'stage_10_approved_date' },
  { num: 11, label: 'Paid', field: 'stage_11_payment_date' },
];

export function StoreTimelineView({ poStoreId, user, onBack }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeAction, setActiveAction] = useState(null);

  async function loadTimeline() {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(`/api/po-stores/${poStoreId}/timeline`);
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTimeline();
  }, [poStoreId]);

  async function handleResolveHold(holdId) {
    try {
      const res = await apiRequest(`/api/po-stores/${poStoreId}/holds/${holdId}/resolve`, {
        method: 'POST',
        body: { actualEndDate: new Date().toISOString().slice(0, 10) },
      });
      setData(res);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDownloadDoc(doc) {
    const token = getStoredToken();
    const res = await fetch(`/api/po-stores/documents/${doc.id}/download`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = doc.file_name;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (loading) return <div className="card card-padded">Loading Store Timeline...</div>;
  if (error && !data) return <div className="alert-box alert-error">{error}</div>;
  if (!data) return null;

  const { poStore, shipments, installation, holds, documents, activityLogs, turnaround } = data;
  const activeHold = holds.find((h) => !h.actual_end_date);
  const canOps = user.role === 'admin' || user.role === 'operations';
  const canSupport = user.role === 'admin' || user.role === 'support';
  const canHold = canOps || canSupport;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          <ArrowLeft size={15} /> Back
        </button>

        <div className="toolbar">
          {canOps && (
            <>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('link_shipment')}>
                <Truck size={14} /> Link Dispatch
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('replacement')}>
                <RefreshCw size={14} /> Replacement Kit
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('deliver')}>
                Mark Delivered
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('assign_install')}>
                <Wrench size={14} /> Assign Install
              </button>
            </>
          )}
          {canSupport && (
            <>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('mark_installed')}>
                <CheckCircle2 size={14} /> Mark Installed
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveAction('sign_report')}>
                <FileCheck size={14} /> Signed Report
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setActiveAction('mark_live')}>
                <Mail size={14} /> Mark Live
              </button>
            </>
          )}
          {canHold && !activeHold && (
            <button type="button" className="btn btn-danger-soft btn-sm" onClick={() => setActiveAction('place_hold')}>
              <PauseCircle size={14} /> Place On Hold
            </button>
          )}
        </div>
      </div>

      {error && <div className="alert-box alert-error">{error}</div>}

      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
            <span className="badge" style={{ background: 'rgba(56,189,248,0.28)', color: '#e0f2fe', borderColor: 'rgba(186,230,253,0.3)' }}>
              Store Rollout Timeline
            </span>
            <span className="badge" style={{ background: 'rgba(255,255,255,0.16)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}>
              Stage {poStore.current_stage} of 11
            </span>
            {activeHold && (
              <span className="badge badge-rose">ON HOLD ({activeHold.owner_side})</span>
            )}
          </div>
          <h2 className="mono">{poStore.store_code} · {poStore.store_name}</h2>
          <p>
            PO #{poStore.po_no} ({poStore.client_name} · {poStore.brand}) · {poStore.city}, {poStore.state} ({poStore.region})
          </p>
        </div>

        {activeHold && canHold && (
          <button
            type="button"
            className="btn"
            style={{ background: '#fff', color: '#be123c' }}
            onClick={() => handleResolveHold(activeHold.id)}
          >
            <PlayCircle size={15} /> Resolve Hold ({activeHold.reason})
          </button>
        )}
      </section>

      <section className="card card-padded">
        <h3 className="card-title" style={{ marginBottom: 12 }}>11-Stage Lifecycle Progress</h3>
        <div className="timeline-step-rail">
          {STAGES.map((st) => {
            const val = poStore[st.field];
            const isCurrent = poStore.current_stage === st.num;
            const isDone = Boolean(val) || poStore.current_stage > st.num;
            return (
              <div key={st.num} className={`timeline-step-pill ${isCurrent ? 'current' : isDone ? 'done' : ''}`}>
                <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)' }}>STAGE {st.num}</div>
                <div style={{ fontSize: 13, fontWeight: 700, margin: '2px 0' }}>{st.label}</div>
                <div className="mono" style={{ fontSize: 12, color: val ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                  {val || 'Pending'}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <h3 className="card-title">Turnaround Breakdown (Total vs. Excl. Client Holds)</h3>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 10 }}>
            {turnaround.map((t) => (
              <div
                key={t.key}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '10px 12px',
                  borderRadius: 10,
                  background: 'var(--bg-subtle)',
                  border: '1px solid var(--border-light)',
                }}
              >
                <span style={{ fontSize: 13, fontWeight: 600 }}>{t.label}</span>
                {t.totalDays === null ? (
                  <span className="badge badge-slate">Pending</span>
                ) : (
                  <span className="mono" style={{ fontSize: 12, fontWeight: 700 }}>
                    {t.totalDays}d total · {t.netDaysExclClientHolds}d net
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <h3 className="card-title">Linked Dispatch Shipments ({shipments.length})</h3>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 10 }}>
            {shipments.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No courier shipment linked yet.</div>
            ) : (
              shipments.map((sh) => (
                <div
                  key={sh.link_id}
                  style={{
                    padding: 12,
                    borderRadius: 10,
                    border: '1px solid var(--border-light)',
                    background: sh.link_type === 'replacement' ? '#fffbeb' : '#fff',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <strong className="mono">{sh.docket_no}</strong>
                    <span className={`badge ${sh.link_type === 'replacement' ? 'badge-amber' : 'badge-indigo'}`}>
                      {sh.link_type} · {sh.courier_status}
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    Edge: {sh.edge_serial} | Rtr: {sh.router_serial}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                    Sent: {sh.dispatch_date} · Deliv: {sh.delivery_date || 'Pending'}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <h3 className="card-title">Installation Assignment</h3>
          </div>
          <div className="card-padded">
            {!installation ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>Installation not yet assigned.</div>
            ) : (
              <div style={{ display: 'grid', gap: 8, fontSize: 13 }}>
                <div><strong>Type:</strong> <span className="badge badge-indigo">{installation.installer_type.replace(/_/g, ' ')}</span></div>
                {installation.vendor_name && <div><strong>Vendor:</strong> {installation.vendor_name}</div>}
                {installation.bpf_engineer_name && <div><strong>BPF Engineer:</strong> {installation.bpf_engineer_name}</div>}
                {installation.technician_name && <div><strong>Technician:</strong> {installation.technician_name} ({installation.technician_phone})</div>}
                <div><strong>Planned / Actual:</strong> {installation.planned_date || '—'} / {installation.actual_date || 'Pending'}</div>
                <div>
                  <strong>Vendor Cost:</strong>{' '}
                  {installation.vendor_cost === null ? (
                    <span className="badge badge-amber"><Lock size={11} /> Masked</span>
                  ) : (
                    <span className="mono">₹{Number(installation.vendor_cost).toLocaleString('en-IN')}</span>
                  )}
                </div>
                {installation.remarks && <div><strong>Remarks:</strong> {installation.remarks}</div>}
              </div>
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <h3 className="card-title">Holds &amp; Documents</h3>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 12 }}>
            <div>
              <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 6 }}>HOLD HISTORY ({holds.length})</div>
              {holds.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No holds recorded.</div>
              ) : (
                holds.map((h) => (
                  <div key={h.id} style={{ padding: 10, borderRadius: 10, border: '1px solid var(--border-light)', marginBottom: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong style={{ fontSize: 13 }}>{h.reason}</strong>
                      <span className={`badge ${h.actual_end_date ? 'badge-emerald' : 'badge-rose'}`}>
                        {h.actual_end_date ? `Resolved ${h.actual_end_date}` : `Open (${h.owner_side})`}
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                      {h.start_date} → Exp: {h.expected_end_date} · Owner: {h.owner_side}
                    </div>
                  </div>
                ))
              )}
            </div>

            <div>
              <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 6 }}>DOCUMENTS ({documents.length})</div>
              {documents.map((d) => (
                <div
                  key={d.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '8px 10px',
                    borderRadius: 8,
                    border: '1px solid var(--border-light)',
                    marginBottom: 6,
                  }}
                >
                  <div>
                    <div style={{ fontSize: 13, fontWeight: 600 }}>{d.file_name}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                      {d.doc_type} {d.gmail_message_link ? `· ${d.gmail_message_link}` : ''}
                    </div>
                  </div>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleDownloadDoc(d)}>
                    <Download size={13} />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <h3 className="card-title">Store Audit Trail ({activityLogs.length})</h3>
        </div>
        <div className="card-padded" style={{ display: 'grid', gap: 8 }}>
          {activityLogs.map((log) => (
            <div
              key={log.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 12,
                padding: '8px 12px',
                borderRadius: 8,
                background: 'var(--bg-subtle)',
                fontSize: 12,
                flexWrap: 'wrap',
              }}
            >
              <div>
                <span className="badge badge-indigo">{log.action}</span>{' '}
                <strong>{log.actor_email}</strong> · {log.new_value || log.field_name}
              </div>
              <span className="mono" style={{ color: 'var(--text-muted)' }}>{log.created_at}</span>
            </div>
          ))}
        </div>
      </section>

      {activeAction && (
        <StageActionModal
          actionType={activeAction}
          poStore={poStore}
          onClose={() => setActiveAction(null)}
          onCompleted={() => {
            setActiveAction(null);
            loadTimeline();
          }}
        />
      )}
    </div>
  );
}
