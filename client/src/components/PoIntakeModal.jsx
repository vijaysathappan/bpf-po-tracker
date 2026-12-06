import React, { useState } from 'react';
import { createPortal } from 'react-dom';
import { FileText, FileSpreadsheet, PlusCircle, Upload, X, Trash2, Download, CheckCircle2 } from 'lucide-react';
import { apiRequest, apiUpload, getStoredToken } from '../api/client.js';

export function PoIntakeModal({ clients, storesMaster, onClose, onCreated }) {
  const [mode, setMode] = useState('pdf'); // 'pdf' | 'csv' | 'manual'
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  // PDF state
  const [pdfExtracting, setPdfExtracting] = useState(false);
  const [pdfData, setPdfData] = useState(null);
  const [tempPdfToken, setTempPdfToken] = useState('');
  const [originalPdfName, setOriginalPdfName] = useState('');

  // CSV / Migration state
  const [csvText, setCsvText] = useState('');
  const [migrationMode, setMigrationMode] = useState(false);
  const [csvPreview, setCsvPreview] = useState(null);

  // Manual PO state
  const [manual, setManual] = useState({
    poNo: '',
    clientId: clients[0]?.id || '',
    brand: 'Max',
    orderType: 'STANDARD',
    paymentTerms: '',
    poDate: new Date().toISOString().slice(0, 10),
    poReceivedDate: new Date().toISOString().slice(0, 10),
    deliveryDate: '',
    buyerName: '',
    purchaseGroup: '',
    ticketNo: '',
    quoteRef: '',
    indentedBy: '',
    budgetClassification: '',
    deliveryGstin: '',
    subject: '',
    advancePct: '50',
    totalValue: '',
    lineItems: [
      {
        itemNo: '10',
        hsnCode: '',
        itemCode: '',
        itemName: '',
        uom: 'EA',
        qty: '1',
        unitRate: '',
        gstPct: '18',
      },
    ],
    stores: [
      {
        storeCode: storesMaster[0]?.store_code || '',
        storeName: storesMaster[0]?.store_name || '',
        city: storesMaster[0]?.city || '',
        state: storesMaster[0]?.state || '',
        address: '',
        gstin: '',
        managerPhone: '',
        storeValue: '100000',
        advanceAllocated: '50000',
      },
    ],
  });

  async function handlePdfFileChange(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError('');
    setPdfExtracting(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiUpload('/api/pos/parse-pdf', fd);
      const ex = res.extracted || {};
      const matchedClient = clients.find((c) =>
        ex.clientName && c.name.toLowerCase().includes(ex.clientName.toLowerCase().split(' ')[0])
      );
      setPdfData({
        ...ex,
        clientId: matchedClient?.id || clients[0]?.id || '',
      });
      setTempPdfToken(res.tempPdfToken);
      setOriginalPdfName(res.originalPdfName);
    } catch (err) {
      setError(err.message);
    } finally {
      setPdfExtracting(false);
    }
  }

  async function handleConfirmPdf(e) {
    e.preventDefault();
    if (!pdfData) return;
    setError('');
    setSaving(true);
    try {
      await apiRequest('/api/pos', {
        method: 'POST',
        body: {
          ...pdfData,
          sourceType: 'pdf',
          tempPdfToken,
          originalPdfName,
        },
      });
      onCreated();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleCsvFile(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    const txt = await file.text();
    setCsvText(txt);
    setCsvPreview(null);
  }

  async function handlePreviewCsv() {
    setError('');
    try {
      const res = await apiRequest('/api/pos/import-csv', {
        method: 'POST',
        body: { csvText, migrationMode, previewOnly: true },
      });
      setCsvPreview(res);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCommitCsv() {
    setError('');
    setSaving(true);
    try {
      await apiRequest('/api/pos/import-csv', {
        method: 'POST',
        body: { csvText, migrationMode, previewOnly: false },
      });
      onCreated();
    } catch (err) {
      setError(err.details?.errors?.join(' | ') || err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleDownloadTemplate() {
    const token = getStoredToken();
    const res = await fetch(`/api/pos/csv-template?mode=${migrationMode ? 'migration' : 'import'}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bpf-po-${migrationMode ? 'migration' : 'import'}-template.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function updateManualLine(idx, patch) {
    const copy = [...manual.lineItems];
    copy[idx] = { ...copy[idx], ...patch };
    setManual({ ...manual, lineItems: copy });
  }

  function updateManualStore(idx, patch) {
    const copy = [...manual.stores];
    copy[idx] = { ...copy[idx], ...patch };
    setManual({ ...manual, stores: copy });
  }

  function pickExistingStore(idx, code) {
    const found = storesMaster.find((s) => s.store_code === code);
    if (found) {
      updateManualStore(idx, {
        storeCode: found.store_code,
        storeName: found.store_name,
        city: found.city,
        state: found.state,
        address: found.address || '',
        gstin: found.gstin || '',
        managerPhone: found.manager_phone || '',
      });
    }
  }

  async function handleManualSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const preparedLines = (manual.lineItems || [])
        .filter((li) => String(li.itemName || '').trim())
        .map((li, i) => {
          const qty = Number(li.qty) || 1;
          const unitRate = Number(li.unitRate) || 0;
          const taxable = Math.round(qty * unitRate * 100) / 100;
          const gstPct = Number(li.gstPct ?? 18);
          const totalGst = Math.round(((taxable * gstPct) / 100) * 100) / 100;
          return {
            itemNo: li.itemNo || String((i + 1) * 10),
            hsnCode: li.hsnCode || '',
            itemCode: li.itemCode || '',
            itemName: li.itemName.trim(),
            uom: li.uom || 'EA',
            qty,
            unitRate,
            taxableValue: taxable,
            gstPct,
            igstPct: gstPct,
            totalGst,
            totalValue: Math.round((taxable + totalGst) * 100) / 100,
          };
        });

      const lineTaxableSum = preparedLines.reduce((a, b) => a + b.taxableValue, 0);
      const lineGstSum = preparedLines.reduce((a, b) => a + b.totalGst, 0);

      await apiRequest('/api/pos', {
        method: 'POST',
        body: {
          ...manual,
          clientId: Number(manual.clientId),
          advancePct: Number(manual.advancePct) || 0,
          taxableValue: lineTaxableSum || Number(manual.totalValue) || undefined,
          totalGstValue: lineGstSum || 0,
          grandTotalValue: lineTaxableSum ? lineTaxableSum + lineGstSum : undefined,
          totalValue: Number(manual.totalValue) || lineTaxableSum || undefined,
          sourceType: 'manual',
          lineItems: preparedLines,
          stores: manual.stores.map((s) => ({
            ...s,
            storeValue: Number(s.storeValue) || 0,
            advanceAllocated: Number(s.advanceAllocated) || 0,
          })),
        },
      });
      onCreated();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return createPortal(
    <div className="modal-backdrop">
      <div className="modal-card" style={{ maxWidth: 820 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title">PO Intake &amp; Rollout Migration</h3>
            <p className="card-subtitle">Import client PO PDFs, bulk CSV batches, or enter stores manually</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div style={{ padding: '12px 24px', borderBottom: '1px solid var(--border-light)', background: 'var(--bg-subtle)', flexShrink: 0 }}>
          <div className="tabs">
            <button type="button" className={`tab-btn ${mode === 'pdf' ? 'active' : ''}`} onClick={() => setMode('pdf')}>
              <FileText size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
              PO PDF Upload (Mistral OCR)
            </button>
            <button type="button" className={`tab-btn ${mode === 'csv' ? 'active' : ''}`} onClick={() => setMode('csv')}>
              <FileSpreadsheet size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
              CSV / Migration
            </button>
            <button type="button" className={`tab-btn ${mode === 'manual' ? 'active' : ''}`} onClick={() => setMode('manual')}>
              <PlusCircle size={14} style={{ marginRight: 6, verticalAlign: '-2px' }} />
              Manual Entry
            </button>
          </div>
        </div>

        <div className="modal-body">
          {error && <div className="alert-box alert-error">{error}</div>}

          {mode === 'pdf' && (
            <form onSubmit={handleConfirmPdf} style={{ display: 'grid', gap: 16 }}>
              <label
                style={{
                  border: '2px dashed var(--border-strong)',
                  borderRadius: 12,
                  padding: 20,
                  textAlign: 'center',
                  cursor: 'pointer',
                  background: 'var(--bg-subtle)',
                }}
              >
                <Upload size={22} style={{ color: 'var(--accent-indigo)', marginBottom: 6 }} />
                <div style={{ fontWeight: 700, fontSize: 14 }}>
                  {pdfExtracting ? 'Extracting Landmark PO PDF...' : originalPdfName || 'Click to upload Landmark PO PDF'}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  Extracts PO header, line items, and multi-store rows into an editable preview
                </div>
                <input type="file" accept="application/pdf" style={{ display: 'none' }} onChange={handlePdfFileChange} />
              </label>

              {pdfData && (
                <>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    <span className={`badge ${pdfData.extractor === 'mistral_ocr_agent' ? 'badge-emerald' : 'badge-sky'}`}>
                      {pdfData.extractor === 'mistral_ocr_agent'
                        ? 'Mistral OCR + Guardrailed Agent'
                        : 'Built-in Document Parser'}
                    </span>
                    {pdfData.aiUsage && (
                      <span className="badge badge-indigo mono">
                        {pdfData.aiUsage.pagesProcessed}p · {Number(pdfData.aiUsage.totalTokens || 0).toLocaleString('en-US')} tokens · ${pdfData.aiUsage.estimatedCostUsd}
                      </span>
                    )}
                    <span className="badge badge-slate mono">
                      Total: ₹{Number(pdfData.totalValue || 0).toLocaleString('en-IN')} · Adv: {pdfData.advancePct || 0}%
                    </span>
                  </div>

                  {pdfData.warnings?.length > 0 && (
                    <div className="alert-box alert-info">{pdfData.warnings.join(' ')}</div>
                  )}

                  <div className="form-grid">
                    <div className="form-field">
                      <label>PO Number *</label>
                      <input
                        className="input mono"
                        value={pdfData.poNo}
                        onChange={(e) => setPdfData({ ...pdfData, poNo: e.target.value })}
                        required
                      />
                    </div>
                    <div className="form-field">
                      <label>Client *</label>
                      <select
                        className="select"
                        value={pdfData.clientId}
                        onChange={(e) => setPdfData({ ...pdfData, clientId: Number(e.target.value) })}
                      >
                        {clients.map((c) => (
                          <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                      </select>
                    </div>
                    <div className="form-field">
                      <label>Brand</label>
                      <input
                        className="input"
                        value={pdfData.brand}
                        onChange={(e) => setPdfData({ ...pdfData, brand: e.target.value })}
                      />
                    </div>
                    <div className="form-field">
                      <label>PO Date</label>
                      <input
                        type="date"
                        className="input"
                        value={pdfData.poDate}
                        onChange={(e) => setPdfData({ ...pdfData, poDate: e.target.value })}
                      />
                    </div>
                    <div className="form-field">
                      <label>PO Received Date</label>
                      <input
                        type="date"
                        className="input"
                        value={pdfData.poReceivedDate || pdfData.poDate}
                        onChange={(e) => setPdfData({ ...pdfData, poReceivedDate: e.target.value })}
                      />
                    </div>
                    <div className="form-field">
                      <label>PO Total Value (Basic / Taxable INR)</label>
                      <input
                        type="number"
                        className="input mono"
                        value={pdfData.totalValue ?? 0}
                        onChange={(e) => setPdfData({ ...pdfData, totalValue: Number(e.target.value) || 0 })}
                      />
                    </div>
                    <div className="form-field">
                      <label>Order Type / Payment Terms</label>
                      <input
                        className="input"
                        value={[pdfData.orderType, pdfData.paymentTerms].filter(Boolean).join(' · ')}
                        onChange={(e) => setPdfData({ ...pdfData, paymentTerms: e.target.value })}
                      />
                    </div>
                    <div className="form-field">
                      <label>Delivery Date / Delivery GSTIN</label>
                      <input
                        className="input mono"
                        value={[pdfData.deliveryDate, pdfData.deliveryGstin].filter(Boolean).join(' · ')}
                        onChange={(e) => setPdfData({ ...pdfData, deliveryGstin: e.target.value })}
                      />
                    </div>
                    <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                      <label>Subject / Reference (Ticket / Quote / Buyer)</label>
                      <input
                        className="input"
                        value={pdfData.subject || [pdfData.ticketNo && `Ticket ${pdfData.ticketNo}`, pdfData.quoteRef && `Quote ${pdfData.quoteRef}`, pdfData.buyerName].filter(Boolean).join(' · ')}
                        onChange={(e) => setPdfData({ ...pdfData, subject: e.target.value })}
                      />
                    </div>
                  </div>

                  {pdfData.lineItems?.length > 0 && (
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 6 }}>
                        Extracted Line Items ({pdfData.lineItems.length}) · Basic ₹{Number(pdfData.taxableValue || pdfData.totalValue || 0).toLocaleString('en-IN')} + GST ₹{Number(pdfData.totalGstValue || 0).toLocaleString('en-IN')} = Grand Total ₹{Number(pdfData.grandTotalValue || pdfData.totalValue || 0).toLocaleString('en-IN')}
                      </div>
                      <div className="table-wrap" style={{ maxHeight: 160, overflowY: 'auto', border: '1px solid var(--border-light)', borderRadius: 10 }}>
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>HSN / Code</th>
                              <th>Description</th>
                              <th>Qty / UOM</th>
                              <th>Rate</th>
                              <th>GST</th>
                              <th>Total</th>
                            </tr>
                          </thead>
                          <tbody>
                            {pdfData.lineItems.map((li, i) => (
                              <tr key={i}>
                                <td className="mono" style={{ fontSize: 11.5 }}>{li.hsnCode || '—'}{li.itemCode ? ` / ${li.itemCode}` : ''}</td>
                                <td style={{ fontSize: 12.5, fontWeight: 600 }}>{li.itemName}</td>
                                <td className="mono" style={{ fontSize: 12 }}>{li.qty} {li.uom || 'EA'}</td>
                                <td className="mono" style={{ fontSize: 12 }}>₹{Number(li.unitRate || 0).toLocaleString('en-IN')}</td>
                                <td className="mono" style={{ fontSize: 12 }}>{li.gstPct ?? 18}%</td>
                                <td className="mono" style={{ fontSize: 12, fontWeight: 700 }}>₹{Number(li.totalValue || li.taxableValue || 0).toLocaleString('en-IN')}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  <div>
                    <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>
                      Extracted Stores ({pdfData.stores.length})
                    </div>
                    <div className="table-wrap" style={{ maxHeight: 220, overflowY: 'auto', border: '1px solid var(--border-light)', borderRadius: 10 }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Code</th>
                            <th>Store Name</th>
                            <th>City / State</th>
                            <th>Value</th>
                            <th>Advance</th>
                          </tr>
                        </thead>
                        <tbody>
                          {pdfData.stores.map((st, idx) => (
                            <tr key={idx}>
                              <td className="mono">{st.storeCode}</td>
                              <td>{st.storeName}</td>
                              <td>{st.city}, {st.state} ({st.region})</td>
                              <td className="mono">{st.storeValue}</td>
                              <td className="mono">{st.advanceAllocated}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="mobile-cards" style={{ padding: 0, maxHeight: 220, overflowY: 'auto' }}>
                      {pdfData.stores.map((st, idx) => (
                        <div key={idx} className="mobile-record-card">
                          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                            <strong className="mono">{st.storeCode}</strong>
                            <span className="mono" style={{ fontSize: 12 }}>₹{st.storeValue}</span>
                          </div>
                          <div style={{ fontSize: 13, fontWeight: 600 }}>{st.storeName}</div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                            {st.city}, {st.state} ({st.region})
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                    <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
                    <button type="submit" className="btn btn-primary" disabled={saving || pdfData.stores.length === 0}>
                      <CheckCircle2 size={15} />
                      {saving ? 'Importing...' : `Confirm & Create PO (${pdfData.stores.length} stores)`}
                    </button>
                  </div>
                </>
              )}
            </form>
          )}

          {mode === 'csv' && (
            <div style={{ display: 'grid', gap: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={migrationMode}
                    onChange={(e) => {
                      setMigrationMode(e.target.checked);
                      setCsvPreview(null);
                    }}
                  />
                  Open PO Migration Mode (imports current stages 1–11, historical dates &amp; docket links)
                </label>

                <button type="button" className="btn btn-secondary btn-sm" onClick={handleDownloadTemplate}>
                  <Download size={14} /> Download CSV Template
                </button>
              </div>

              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <input type="file" accept=".csv,text/csv" onChange={handleCsvFile} />
              </div>

              <div className="form-field">
                <label>Or Paste CSV Rows</label>
                <textarea
                  className="input mono"
                  style={{ height: 140, padding: 10, fontSize: 12, resize: 'vertical' }}
                  placeholder="po_no,client_name,brand,po_date,po_received_date,advance_pct,store_code,store_name,city,state,store_value,advance_allocated"
                  value={csvText}
                  onChange={(e) => {
                    setCsvText(e.target.value);
                    setCsvPreview(null);
                  }}
                />
              </div>

              {csvPreview && (
                <div className={`alert-box ${csvPreview.errors?.length ? 'alert-error' : 'alert-info'}`}>
                  {csvPreview.errors?.length ? (
                    <div>{csvPreview.errors.join(' | ')}</div>
                  ) : (
                    <div>
                      Ready to import <strong>{csvPreview.preview.length} PO(s)</strong> covering{' '}
                      <strong>{csvPreview.preview.reduce((a, p) => a + p.stores.length, 0)} store(s)</strong>.
                    </div>
                  )}
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                <button type="button" className="btn btn-secondary" onClick={handlePreviewCsv} disabled={!csvText.trim()}>
                  Validate CSV
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleCommitCsv}
                  disabled={saving || !csvText.trim()}
                >
                  {saving ? 'Importing...' : 'Import CSV'}
                </button>
              </div>
            </div>
          )}

          {mode === 'manual' && (
            <form onSubmit={handleManualSubmit} style={{ display: 'grid', gap: 16 }}>
              <div className="form-grid">
                <div className="form-field">
                  <label>PO Number *</label>
                  <input
                    className="input mono"
                    placeholder="100099"
                    value={manual.poNo}
                    onChange={(e) => setManual({ ...manual, poNo: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Client *</label>
                  <select
                    className="select"
                    value={manual.clientId}
                    onChange={(e) => setManual({ ...manual, clientId: e.target.value })}
                  >
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                </div>
                <div className="form-field">
                  <label>Brand *</label>
                  <input
                    className="input"
                    value={manual.brand}
                    onChange={(e) => setManual({ ...manual, brand: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>PO Received Date *</label>
                  <input
                    type="date"
                    className="input"
                    value={manual.poReceivedDate}
                    onChange={(e) => setManual({ ...manual, poReceivedDate: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Order Type</label>
                  <select className="select" value={manual.orderType} onChange={(e) => setManual({ ...manual, orderType: e.target.value })}>
                    <option value="STANDARD">Standard Rollout</option>
                    <option value="OPEX">OPEX</option>
                    <option value="CAPEX">CAPEX</option>
                  </select>
                </div>
                <div className="form-field">
                  <label>Payment Terms</label>
                  <input
                    className="input"
                    placeholder="45days net"
                    value={manual.paymentTerms}
                    onChange={(e) => setManual({ ...manual, paymentTerms: e.target.value })}
                  />
                </div>
                <div className="form-field">
                  <label>Delivery / Target Date</label>
                  <input
                    type="date"
                    className="input"
                    value={manual.deliveryDate}
                    onChange={(e) => setManual({ ...manual, deliveryDate: e.target.value })}
                  />
                </div>
                <div className="form-field">
                  <label>Buyer Name</label>
                  <input
                    className="input"
                    placeholder="Buyer / Initiator"
                    value={manual.buyerName}
                    onChange={(e) => setManual({ ...manual, buyerName: e.target.value })}
                  />
                </div>
                <div className="form-field">
                  <label>Ticket # / Quote Ref</label>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <input
                      className="input mono"
                      style={{ flex: 1 }}
                      placeholder="Ticket #"
                      value={manual.ticketNo}
                      onChange={(e) => setManual({ ...manual, ticketNo: e.target.value })}
                    />
                    <input
                      className="input mono"
                      style={{ flex: 1 }}
                      placeholder="Quote Ref"
                      value={manual.quoteRef}
                      onChange={(e) => setManual({ ...manual, quoteRef: e.target.value })}
                    />
                  </div>
                </div>
                <div className="form-field">
                  <label>Delivery GSTIN</label>
                  <input
                    className="input mono"
                    placeholder="29AAACL2937J2Z9"
                    value={manual.deliveryGstin}
                    onChange={(e) => setManual({ ...manual, deliveryGstin: e.target.value.toUpperCase() })}
                  />
                </div>
                <div className="form-field">
                  <label>Budget Classification</label>
                  <input
                    className="input"
                    placeholder="Existing Store / New Rollout"
                    value={manual.budgetClassification}
                    onChange={(e) => setManual({ ...manual, budgetClassification: e.target.value })}
                  />
                </div>
                <div className="form-field">
                  <label>Indented By (Email)</label>
                  <input
                    className="input"
                    placeholder="indenter@client.com"
                    value={manual.indentedBy}
                    onChange={(e) => setManual({ ...manual, indentedBy: e.target.value })}
                  />
                </div>
                <div className="form-field" style={{ gridColumn: '1 / -1' }}>
                  <label>Subject / Description</label>
                  <input
                    className="input"
                    placeholder="EB-Bipolar Factory Private Limited - Service / Hardware Rollout"
                    value={manual.subject}
                    onChange={(e) => setManual({ ...manual, subject: e.target.value })}
                  />
                </div>
              </div>

              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>Line Items &amp; Tax Schedule ({manual.lineItems.length})</strong>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() =>
                      setManual({
                        ...manual,
                        lineItems: [
                          ...manual.lineItems,
                          { itemNo: String((manual.lineItems.length + 1) * 10), hsnCode: '', itemCode: '', itemName: '', uom: 'EA', qty: '1', unitRate: '', gstPct: '18' },
                        ],
                      })
                    }
                  >
                    + Add Line Item
                  </button>
                </div>
                <div style={{ display: 'grid', gap: 8 }}>
                  {manual.lineItems.map((li, idx) => (
                    <div key={idx} style={{ border: '1px solid var(--border-light)', borderRadius: 10, padding: 10, background: 'var(--bg-subtle)', display: 'grid', gap: 8 }}>
                      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                        <input className="input" style={{ gridColumn: '1 / 3' }} placeholder="Material / Service Description" value={li.itemName} onChange={(e) => updateManualLine(idx, { itemName: e.target.value })} />
                        <input className="input mono" placeholder="HSN / SAC" value={li.hsnCode} onChange={(e) => updateManualLine(idx, { hsnCode: e.target.value })} />
                        <input className="input mono" placeholder="Item Code" value={li.itemCode} onChange={(e) => updateManualLine(idx, { itemCode: e.target.value })} />
                        <input type="number" className="input mono" placeholder="Qty" value={li.qty} onChange={(e) => updateManualLine(idx, { qty: e.target.value })} />
                        <input type="number" step="0.01" className="input mono" placeholder="Unit Cost" value={li.unitRate} onChange={(e) => updateManualLine(idx, { unitRate: e.target.value })} />
                        <input className="input" placeholder="UOM (EA)" value={li.uom} onChange={(e) => updateManualLine(idx, { uom: e.target.value })} />
                        <input type="number" className="input mono" placeholder="GST %" value={li.gstPct} onChange={(e) => updateManualLine(idx, { gstPct: e.target.value })} />
                        <div className="mono" style={{ display: 'flex', alignItems: 'center', fontSize: 12, fontWeight: 700, paddingLeft: 4 }}>
                          Total: ₹{Math.round(((Number(li.qty) || 0) * (Number(li.unitRate) || 0) * (1 + (Number(li.gstPct) || 0) / 100))).toLocaleString('en-IN')}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>Stores on PO ({manual.stores.length})</strong>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() =>
                      setManual({
                        ...manual,
                        stores: [
                          ...manual.stores,
                          { storeCode: '', storeName: '', city: '', state: '', storeValue: '100000', advanceAllocated: '50000' },
                        ],
                      })
                    }
                  >
                    + Add Store Row
                  </button>
                </div>

                <div style={{ display: 'grid', gap: 10 }}>
                  {manual.stores.map((st, idx) => (
                    <div
                      key={idx}
                      style={{
                        border: '1px solid var(--border-light)',
                        borderRadius: 10,
                        padding: 12,
                        background: 'var(--bg-subtle)',
                        display: 'grid',
                        gap: 8,
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                        <select
                          className="select"
                          style={{ flex: 1 }}
                          value=""
                          onChange={(e) => pickExistingStore(idx, e.target.value)}
                        >
                          <option value="">Quick-fill from Dispatch Store Master...</option>
                          {storesMaster.map((m) => (
                            <option key={m.id} value={m.store_code}>
                              {m.store_code} — {m.store_name} ({m.city})
                            </option>
                          ))}
                        </select>
                        {manual.stores.length > 1 && (
                          <button
                            type="button"
                            className="btn btn-danger-soft btn-sm"
                            onClick={() =>
                              setManual({
                                ...manual,
                                stores: manual.stores.filter((_, i) => i !== idx),
                              })
                            }
                          >
                            <Trash2 size={14} />
                          </button>
                        )}
                      </div>

                      <div className="form-grid">
                        <input
                          className="input mono"
                          placeholder="Store Code *"
                          value={st.storeCode}
                          onChange={(e) => updateManualStore(idx, { storeCode: e.target.value })}
                          required
                        />
                        <input
                          className="input"
                          placeholder="Store Name *"
                          value={st.storeName}
                          onChange={(e) => updateManualStore(idx, { storeName: e.target.value })}
                          required
                        />
                        <input
                          className="input"
                          placeholder="City *"
                          value={st.city}
                          onChange={(e) => updateManualStore(idx, { city: e.target.value })}
                          required
                        />
                        <input
                          className="input"
                          placeholder="State *"
                          value={st.state}
                          onChange={(e) => updateManualStore(idx, { state: e.target.value })}
                          required
                        />
                        <input
                          type="number"
                          className="input mono"
                          placeholder="Store Value (INR)"
                          value={st.storeValue}
                          onChange={(e) => updateManualStore(idx, { storeValue: e.target.value })}
                        />
                        <input
                          type="number"
                          className="input mono"
                          placeholder="Advance Allocated"
                          value={st.advanceAllocated}
                          onChange={(e) => updateManualStore(idx, { advanceAllocated: e.target.value })}
                        />
                        <input
                          className="input mono"
                          placeholder="Location GSTIN"
                          value={st.gstin || ''}
                          onChange={(e) => updateManualStore(idx, { gstin: e.target.value.toUpperCase() })}
                        />
                        <input
                          className="input"
                          placeholder="Delivery Address"
                          value={st.address || ''}
                          onChange={(e) => updateManualStore(idx, { address: e.target.value })}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? 'Creating PO...' : 'Create Purchase Order'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
