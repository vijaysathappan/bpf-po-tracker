import React, { useEffect, useState } from 'react';
import {
  Sparkles,
  Cpu,
  FileText,
  Coins,
  Activity,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Download,
  Search,
  UserCheck,
  Flame,
} from 'lucide-react';
import { apiRequest, getStoredToken } from '../api/client.js';

export function AiUsageMetrics() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actorFilter, setActorFilter] = useState('');
  const [query, setQuery] = useState('');

  async function loadUsage(customActor = actorFilter, customQuery = query) {
    setLoading(true);
    setError('');
    try {
      const qs = new URLSearchParams({ limit: '150' });
      if (customActor) qs.set('actorEmail', customActor);
      if (customQuery) qs.set('q', customQuery);
      const res = await apiRequest(`/api/ai/usage?${qs.toString()}`);
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadUsage();
  }, [actorFilter]);

  async function handleExportCsv() {
    const token = getStoredToken();
    const res = await fetch('/api/ai/usage/export.csv', {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bpf-ai-token-audit-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const summary = data?.summary || {};
  const byModel = data?.byModel || [];
  const byDay = data?.byDay || [];
  const byUser = data?.byUser || [];
  const recentLogs = data?.recentLogs || [];
  const maxUserTokens = Math.max(1, ...byUser.map((u) => Number(u.totalTokens || 0)));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
      <section className="hero-banner" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
            <span className="badge" style={{ background: 'rgba(56,189,248,0.28)', color: '#e0f2fe', borderColor: 'rgba(186,230,253,0.3)' }}>
              <Sparkles size={13} /> Mistral Document AI &amp; Guardrails
            </span>
            <span
              className="badge"
              style={{
                background: data?.configured ? 'rgba(20,184,166,0.3)' : 'rgba(245,158,11,0.3)',
                color: '#fff',
                borderColor: 'rgba(255,255,255,0.25)',
              }}
            >
              {data?.configured ? `Active · ${data.models?.ocr} + ${data.models?.extract}` : 'Fallback Parser · Add MISTRAL_API_KEY in .env'}
            </span>
          </div>
          <h2>AI Extraction &amp; User Token Burst Audit</h2>
          <p>
            Track which team member triggered Mistral OCR, how many tokens each extraction burst consumed, extracted PO fields, and cost audit history.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary" onClick={() => loadUsage()} disabled={loading}>
            <RefreshCw size={15} /> {loading ? 'Refreshing...' : 'Refresh Telemetry'}
          </button>
          <button
            type="button"
            className="btn"
            style={{ background: 'rgba(255,255,255,0.14)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}
            onClick={handleExportCsv}
          >
            <Download size={15} /> Export Audit CSV
          </button>
        </div>
      </section>

      {error && <div className="alert-box alert-error">{error}</div>}

      <section className="kpi-grid" style={{ marginBottom: 0 }}>
        <div className="kpi-card">
          <div>
            <div className="kpi-label">Total Tokens Consumed</div>
            <div className="kpi-value">{Number(summary.totalTokens || 0).toLocaleString('en-US')}</div>
            <div className="kpi-foot">
              {Number(summary.totalPromptTokens || 0).toLocaleString('en-US')} in · {Number(summary.totalCompletionTokens || 0).toLocaleString('en-US')} out
            </div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(224,242,254,0.9)', color: '#0284c7' }}>
            <Cpu size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">OCR Pages Processed</div>
            <div className="kpi-value">{Number(summary.totalPagesProcessed || 0).toLocaleString('en-US')}</div>
            <div className="kpi-foot">{summary.totalCalls ?? 0} extraction call(s)</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(204,251,241,0.9)', color: '#0d9488' }}>
            <FileText size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">Estimated AI Spend</div>
            <div className="kpi-value">${Number(summary.estimatedCostUsd || 0).toFixed(4)}</div>
            <div className="kpi-foot">Avg latency: {summary.avgLatencyMs ?? 0} ms</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(254,243,199,0.9)', color: '#d97706' }}>
            <Coins size={20} />
          </div>
        </div>

        <div className="kpi-card">
          <div>
            <div className="kpi-label">Pipeline Reliability</div>
            <div className="kpi-value">{summary.successRatePct ?? 100}%</div>
            <div className="kpi-foot">{summary.successCalls ?? 0} ok · {summary.errorCalls ?? 0} fallback</div>
          </div>
          <div className="kpi-icon" style={{ background: 'rgba(224,242,254,0.9)', color: '#0e7490' }}>
            <Activity size={20} />
          </div>
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <UserCheck size={16} style={{ marginRight: 8, verticalAlign: '-2px' }} />
                Token Burst by Team Member
              </h3>
              <p className="card-subtitle">Click a user to filter audit logs by their extractions &amp; token bursts</p>
            </div>
            {actorFilter && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActorFilter('')}>
                Clear User Filter
              </button>
            )}
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 10 }}>
            {byUser.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No user extractions recorded yet.</div>
            ) : (
              byUser.map((u) => {
                const pct = Math.min(100, Math.round((Number(u.totalTokens || 0) / maxUserTokens) * 100));
                const isSelected = actorFilter.toLowerCase() === u.actorEmail.toLowerCase();
                return (
                  <button
                    key={u.actorEmail}
                    type="button"
                    onClick={() => setActorFilter(isSelected ? '' : u.actorEmail)}
                    style={{
                      width: '100%',
                      textAlign: 'left',
                      padding: '12px 14px',
                      borderRadius: 12,
                      border: isSelected ? '1.5px solid var(--accent-indigo)' : '1px solid var(--border-light)',
                      background: isSelected ? 'rgba(224,242,254,0.75)' : 'rgba(255,255,255,0.65)',
                      cursor: 'pointer',
                      display: 'grid',
                      gap: 6,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                      <div>
                        <strong style={{ fontSize: 13.5 }}>{u.actorName}</strong>{' '}
                        <span className="badge badge-slate" style={{ fontSize: 10 }}>{u.actorRole}</span>
                        <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                          {u.actorEmail} · {u.calls} call(s) · {u.pagesProcessed} page(s)
                        </div>
                      </div>
                      <div style={{ textAlign: 'right' }}>
                        <div className="mono" style={{ fontWeight: 800, fontSize: 13.5 }}>
                          {Number(u.totalTokens || 0).toLocaleString('en-US')} tok ({u.sharePct}%)
                        </div>
                        <div className="mono" style={{ fontSize: 11, color: 'var(--accent-amber)' }}>
                          <Flame size={11} style={{ verticalAlign: '-1px', marginRight: 3 }} />
                          Peak burst: {Number(u.maxBurstTokens || 0).toLocaleString('en-US')} · ${Number(u.estimatedCostUsd || 0).toFixed(4)}
                        </div>
                      </div>
                    </div>
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${pct}%`, background: 'linear-gradient(90deg, #0ea5e9, #0d9488)' }} />
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Model &amp; Daily Usage Breakdown</h3>
              <p className="card-subtitle">OCR page volume vs structured JSON agent tokens</p>
            </div>
          </div>
          <div className="card-padded" style={{ display: 'grid', gap: 12 }}>
            {byModel.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No Mistral AI operations logged yet.</div>
            ) : (
              byModel.map((m) => (
                <div
                  key={`${m.model}-${m.operation}`}
                  style={{
                    padding: '10px 13px',
                    borderRadius: 11,
                    border: '1px solid var(--border-light)',
                    background: 'rgba(255,255,255,0.65)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 10,
                  }}
                >
                  <div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: 12.5 }}>{m.model}</div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                      {m.operation} · {m.calls} call(s) · {m.pagesProcessed} pages
                    </div>
                  </div>
                  <div className="mono" style={{ textAlign: 'right', fontSize: 12.5 }}>
                    <strong>{Number(m.totalTokens || 0).toLocaleString('en-US')} tok</strong>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>${Number(m.estimatedCostUsd || 0).toFixed(4)}</div>
                  </div>
                </div>
              ))
            )}

            {byDay.length > 0 && (
              <div style={{ paddingTop: 10, borderTop: '1px solid var(--border-light)', display: 'grid', gap: 6 }}>
                <strong style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Daily Activity</strong>
                {byDay.map((d) => (
                  <div key={d.day} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                    <span className="mono">{d.day}</span>
                    <span className="mono">
                      {Number(d.totalTokens || 0).toLocaleString('en-US')} tok · {d.pagesProcessed}p · ${Number(d.estimatedCostUsd || 0).toFixed(4)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Extraction &amp; Field Audit Log ({recentLogs.length})</h3>
            <p className="card-subtitle">Tracks operator, burst tokens, pages, and exact extracted PO fields per upload</p>
          </div>

          <form
            className="toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              loadUsage();
            }}
          >
            <div className="search-box" style={{ minWidth: 220 }}>
              <Search size={14} />
              <input
                className="input"
                placeholder="Search user, PO #, PDF name..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-secondary btn-sm">Filter</button>
          </form>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Document &amp; Linked PO</th>
                <th>Operator</th>
                <th>Model &amp; Extracted Scope</th>
                <th>Pages / Token Burst</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {recentLogs.map((log) => {
                const ef = log.extractedFields || {};
                return (
                  <tr key={log.id}>
                    <td className="mono" style={{ fontSize: 12 }}>{log.created_at}</td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{log.document_name || 'PO PDF'}</div>
                      {(log.po_no || ef.poNo) && (
                        <span className="badge badge-indigo mono">PO #{log.po_no || ef.poNo}</span>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>{log.actor_email || 'system'}</td>
                    <td>
                      <div className="mono" style={{ fontWeight: 600, fontSize: 12 }}>
                        {log.model} · <span style={{ color: 'var(--text-muted)' }}>{log.operation}</span>
                      </div>
                      {ef.fieldsCaptured?.length > 0 && (
                        <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 3 }}>
                          {ef.storesCount || 0} loc · {ef.lineItemsCount || 0} item(s) · {ef.fieldsCaptured.length} fields ({ef.fieldsCaptured.slice(0, 5).join(', ')}{ef.fieldsCaptured.length > 5 ? '…' : ''})
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      <div>{log.pages_processed} page(s) · <strong>{Number(log.total_tokens || 0).toLocaleString('en-US')}</strong> tok</div>
                      <div style={{ color: 'var(--text-muted)' }}>
                        In {log.prompt_tokens} / Out {log.completion_tokens} · {log.latency_ms}ms · ${Number(log.estimated_cost_usd || 0).toFixed(4)}
                      </div>
                    </td>
                    <td>
                      {log.status === 'success' ? (
                        <span className="badge badge-emerald">
                          <CheckCircle2 size={12} /> Success
                        </span>
                      ) : (
                        <span className="badge badge-amber" title={log.error_message}>
                          <AlertTriangle size={12} /> Fallback
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
              {recentLogs.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 28 }}>
                    No extraction audit records match the active filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="mobile-cards">
          {recentLogs.map((log) => (
            <div key={log.id} className="mobile-record-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <strong style={{ fontSize: 13 }}>{log.document_name || 'PO PDF'}</strong>
                <span className={`badge ${log.status === 'success' ? 'badge-emerald' : 'badge-amber'}`}>{log.status}</span>
              </div>
              <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                {log.actor_email || 'system'} · {log.model} · {log.pages_processed}p · {Number(log.total_tokens || 0).toLocaleString('en-US')} tok
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
