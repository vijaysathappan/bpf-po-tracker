import React, { useEffect, useState } from 'react';
import { X, ShieldAlert } from 'lucide-react';
import { apiRequest, apiUpload } from '../api/client.js';

export function StageActionModal({ actionType, poStore, onClose, onCompleted }) {
  const [shipments, setShipments] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [holdOptions, setHoldOptions] = useState({ reasons: [], ownerSides: [] });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const today = new Date().toISOString().slice(0, 10);

  const [shipmentForm, setShipmentForm] = useState({
    shipmentId: '',
    linkType: actionType === 'replacement' ? 'replacement' : 'primary',
    markOriginalFaulty: actionType === 'replacement',
    notes: '',
  });
  const [deliverForm, setDeliverForm] = useState({ deliveryDate: today, receivedBy: '', notes: '' });
  const [installAssignForm, setInstallAssignForm] = useState({
    installerType: 'third_party_vendor',
    vendorId: '',
    technicianName: '',
    technicianPhone: '',
    bpfEngineerName: '',
    plannedDate: today,
    assignedDate: today,
    vendorCost: '3500',
    remarks: '',
  });
  const [installedForm, setInstalledForm] = useState({ installDate: today, remarks: '' });
  const [installFiles, setInstallFiles] = useState([]);
  const [reportForm, setReportForm] = useState({
    signOffDate: today,
    storeManagerName: poStore.manager_name || '',
  });
  const [reportFile, setReportFile] = useState(null);
  const [liveForm, setLiveForm] = useState({ liveDate: today, gmailMessageLink: '' });
  const [emlFile, setEmlFile] = useState(null);
  const [holdForm, setHoldForm] = useState({
    reason: 'store not ready (fit-out / civil work)',
    ownerSide: 'client_store',
    startDate: today,
    expectedEndDate: today,
    notes: '',
  });

  useEffect(() => {
    if (actionType === 'link_shipment' || actionType === 'replacement') {
      apiRequest('/api/dispatch/shipments').then((res) => {
        const list = res.shipments || [];
        setShipments(list);
        const matching = list.find((s) => s.store_id === poStore.store_id) || list[0];
        if (matching) {
          setShipmentForm((f) => ({ ...f, shipmentId: String(matching.id) }));
        }
      });
    } else if (actionType === 'assign_install') {
      apiRequest('/api/dispatch/vendors').then((res) => {
        const list = res.vendors || [];
        setVendors(list);
        if (list[0]) {
          setInstallAssignForm((f) => ({
            ...f,
            vendorId: String(list[0].id),
            vendorCost: list[0].standard_rate !== null ? String(list[0].standard_rate) : '0',
          }));
        }
      });
    } else if (actionType === 'place_hold') {
      apiRequest('/api/po-stores/meta/hold-options').then((res) => {
        setHoldOptions(res);
      });
    }
  }, [actionType, poStore.store_id]);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      if (actionType === 'link_shipment' || actionType === 'replacement') {
        await apiRequest(`/api/po-stores/${poStore.id}/link-shipment`, {
          method: 'POST',
          body: {
            ...shipmentForm,
            shipmentId: Number(shipmentForm.shipmentId),
          },
        });
      } else if (actionType === 'deliver') {
        await apiRequest(`/api/po-stores/${poStore.id}/deliver`, {
          method: 'POST',
          body: deliverForm,
        });
      } else if (actionType === 'assign_install') {
        await apiRequest(`/api/po-stores/${poStore.id}/assign-installation`, {
          method: 'POST',
          body: {
            ...installAssignForm,
            vendorId: installAssignForm.vendorId ? Number(installAssignForm.vendorId) : null,
            vendorCost: Number(installAssignForm.vendorCost) || 0,
          },
        });
      } else if (actionType === 'mark_installed') {
        const fd = new FormData();
        fd.append('installDate', installedForm.installDate);
        fd.append('remarks', installedForm.remarks);
        for (const f of installFiles) fd.append('photos', f);
        await apiUpload(`/api/po-stores/${poStore.id}/install`, fd);
      } else if (actionType === 'sign_report') {
        if (!reportFile) throw new Error('Please attach the signed installation report (PDF or photo).');
        const fd = new FormData();
        fd.append('signOffDate', reportForm.signOffDate);
        fd.append('storeManagerName', reportForm.storeManagerName);
        fd.append('report', reportFile);
        await apiUpload(`/api/po-stores/${poStore.id}/sign-report`, fd);
      } else if (actionType === 'mark_live') {
        const fd = new FormData();
        fd.append('liveDate', liveForm.liveDate);
        fd.append('gmailMessageLink', liveForm.gmailMessageLink);
        if (emlFile) fd.append('welcomeEml', emlFile);
        await apiUpload(`/api/po-stores/${poStore.id}/live`, fd);
      } else if (actionType === 'place_hold') {
        await apiRequest(`/api/po-stores/${poStore.id}/holds`, {
          method: 'POST',
          body: holdForm,
        });
      }
      onCompleted();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const TITLES = {
    link_shipment: 'Stage 2: Link Dispatch Shipment',
    replacement: 'Link Faulty Device Replacement',
    deliver: 'Stage 3: Record Courier Delivery',
    assign_install: 'Stage 4: Assign Installation',
    mark_installed: 'Stage 5: Mark Installed',
    sign_report: 'Stage 6: Upload Signed Report',
    mark_live: 'Stage 7: Mark Onboarded / Live',
    place_hold: 'Place PO-Store On Hold',
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div className="card-header">
          <div>
            <h3 className="card-title">{TITLES[actionType]}</h3>
            <p className="card-subtitle">
              PO #{poStore.po_no} · Store {poStore.store_code} ({poStore.store_name})
            </p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ display: 'grid', gap: 14 }}>
            {error && <div className="alert-box alert-error">{error}</div>}

            {(actionType === 'link_shipment' || actionType === 'replacement') && (
              <>
                {actionType === 'replacement' && (
                  <div className="alert-box alert-info">
                    Replacement dispatches link to the same PO-store <strong>without resetting any existing stage dates</strong>.
                  </div>
                )}
                <div className="form-field">
                  <label>Select Existing Dispatch Shipment *</label>
                  <select
                    className="select"
                    value={shipmentForm.shipmentId}
                    onChange={(e) => setShipmentForm({ ...shipmentForm, shipmentId: e.target.value })}
                    required
                  >
                    <option value="">Select docket...</option>
                    {shipments.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.docket_no} — Store {s.store_code} ({s.edge_serial}) [{s.courier_status}]
                      </option>
                    ))}
                  </select>
                </div>
                {actionType === 'replacement' && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}>
                    <input
                      type="checkbox"
                      checked={shipmentForm.markOriginalFaulty}
                      onChange={(e) => setShipmentForm({ ...shipmentForm, markOriginalFaulty: e.target.checked })}
                    />
                    Mark primary dispatch as faulty / RTO in Dispatch cycle
                  </label>
                )}
                <div className="form-field">
                  <label>Notes</label>
                  <input
                    className="input"
                    value={shipmentForm.notes}
                    onChange={(e) => setShipmentForm({ ...shipmentForm, notes: e.target.value })}
                  />
                </div>
              </>
            )}

            {actionType === 'deliver' && (
              <div className="form-grid">
                <div className="form-field">
                  <label>Delivery Date *</label>
                  <input
                    type="date"
                    className="input"
                    value={deliverForm.deliveryDate}
                    onChange={(e) => setDeliverForm({ ...deliverForm, deliveryDate: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Received By</label>
                  <input
                    className="input"
                    placeholder="Store manager / security desk"
                    value={deliverForm.receivedBy}
                    onChange={(e) => setDeliverForm({ ...deliverForm, receivedBy: e.target.value })}
                  />
                </div>
              </div>
            )}

            {actionType === 'assign_install' && (
              <>
                <div className="form-grid">
                  <div className="form-field">
                    <label>Installer Type *</label>
                    <select
                      className="select"
                      value={installAssignForm.installerType}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, installerType: e.target.value })}
                    >
                      <option value="third_party_vendor">Third-party vendor</option>
                      <option value="store_manager_assisted">Store-manager assisted (Remote BPF)</option>
                      <option value="bpf_engineer">BPF engineer on site</option>
                    </select>
                  </div>
                  <div className="form-field">
                    <label>Assigned Date *</label>
                    <input
                      type="date"
                      className="input"
                      value={installAssignForm.assignedDate}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, assignedDate: e.target.value })}
                      required
                    />
                  </div>
                </div>

                {installAssignForm.installerType === 'third_party_vendor' ? (
                  <div className="form-grid">
                    <div className="form-field">
                      <label>Vendor *</label>
                      <select
                        className="select"
                        value={installAssignForm.vendorId}
                        onChange={(e) => setInstallAssignForm({ ...installAssignForm, vendorId: e.target.value })}
                        required
                      >
                        <option value="">Select vendor...</option>
                        {vendors.map((v) => (
                          <option key={v.id} value={v.id}>{v.name}</option>
                        ))}
                      </select>
                    </div>
                    <div className="form-field">
                      <label>Vendor Cost (INR)</label>
                      <input
                        type="number"
                        className="input mono"
                        value={installAssignForm.vendorCost}
                        onChange={(e) => setInstallAssignForm({ ...installAssignForm, vendorCost: e.target.value })}
                      />
                    </div>
                  </div>
                ) : (
                  <div className="form-field">
                    <label>BPF Engineer Name *</label>
                    <input
                      className="input"
                      placeholder="Engineer guiding / visiting site"
                      value={installAssignForm.bpfEngineerName}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, bpfEngineerName: e.target.value })}
                      required
                    />
                  </div>
                )}

                <div className="form-grid">
                  <div className="form-field">
                    <label>Technician Name</label>
                    <input
                      className="input"
                      value={installAssignForm.technicianName}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, technicianName: e.target.value })}
                    />
                  </div>
                  <div className="form-field">
                    <label>Technician Phone</label>
                    <input
                      className="input"
                      value={installAssignForm.technicianPhone}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, technicianPhone: e.target.value })}
                    />
                  </div>
                  <div className="form-field">
                    <label>Planned Install Date</label>
                    <input
                      type="date"
                      className="input"
                      value={installAssignForm.plannedDate}
                      onChange={(e) => setInstallAssignForm({ ...installAssignForm, plannedDate: e.target.value })}
                    />
                  </div>
                </div>
              </>
            )}

            {actionType === 'mark_installed' && (
              <>
                <div className="form-field">
                  <label>Install Date *</label>
                  <input
                    type="date"
                    className="input"
                    value={installedForm.installDate}
                    onChange={(e) => setInstalledForm({ ...installedForm, installDate: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Site Photos (optional, up to 6)</label>
                  <input type="file" multiple accept="image/*" onChange={(e) => setInstallFiles(Array.from(e.target.files || []))} />
                </div>
                <div className="form-field">
                  <label>Installation Remarks</label>
                  <input
                    className="input"
                    placeholder="Camera mounted at entrance, 4G signal verified"
                    value={installedForm.remarks}
                    onChange={(e) => setInstalledForm({ ...installedForm, remarks: e.target.value })}
                  />
                </div>
              </>
            )}

            {actionType === 'sign_report' && (
              <>
                <div className="form-grid">
                  <div className="form-field">
                    <label>Sign-Off Date *</label>
                    <input
                      type="date"
                      className="input"
                      value={reportForm.signOffDate}
                      onChange={(e) => setReportForm({ ...reportForm, signOffDate: e.target.value })}
                      required
                    />
                  </div>
                  <div className="form-field">
                    <label>Store Manager Name</label>
                    <input
                      className="input"
                      value={reportForm.storeManagerName}
                      onChange={(e) => setReportForm({ ...reportForm, storeManagerName: e.target.value })}
                    />
                  </div>
                </div>
                <div className="form-field">
                  <label>Signed Installation Report (PDF or Photo) *</label>
                  <input
                    type="file"
                    accept="application/pdf,image/*"
                    onChange={(e) => setReportFile(e.target.files?.[0] || null)}
                    required
                  />
                </div>
              </>
            )}

            {actionType === 'mark_live' && (
              <>
                <div className="alert-box alert-info" style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                  <ShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>
                    <strong>Credential Policy:</strong> Never enter dashboard passwords. Any password lines inside an uploaded <code>.eml</code> are automatically redacted.
                  </span>
                </div>
                <div className="form-field">
                  <label>Live / Welcome Mail Date *</label>
                  <input
                    type="date"
                    className="input"
                    value={liveForm.liveDate}
                    onChange={(e) => setLiveForm({ ...liveForm, liveDate: e.target.value })}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Gmail Welcome Message Link</label>
                  <input
                    type="url"
                    className="input"
                    placeholder="https://mail.google.com/mail/u/0/#inbox/..."
                    value={liveForm.gmailMessageLink}
                    onChange={(e) => setLiveForm({ ...liveForm, gmailMessageLink: e.target.value })}
                  />
                </div>
                <div className="form-field">
                  <label>Or Upload Welcome Mail (.eml)</label>
                  <input type="file" accept=".eml,message/rfc822,text/plain" onChange={(e) => setEmlFile(e.target.files?.[0] || null)} />
                </div>
              </>
            )}

            {actionType === 'place_hold' && (
              <>
                <div className="form-grid">
                  <div className="form-field">
                    <label>Hold Reason *</label>
                    <select
                      className="select"
                      value={holdForm.reason}
                      onChange={(e) => setHoldForm({ ...holdForm, reason: e.target.value })}
                    >
                      {(holdOptions.reasons || []).map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  </div>
                  <div className="form-field">
                    <label>Delay Owner Side *</label>
                    <select
                      className="select"
                      value={holdForm.ownerSide}
                      onChange={(e) => setHoldForm({ ...holdForm, ownerSide: e.target.value })}
                    >
                      <option value="client_store">Client / Store (excluded from net SLA)</option>
                      <option value="BPF">BPF</option>
                      <option value="vendor">Vendor</option>
                      <option value="courier">Courier</option>
                    </select>
                  </div>
                  <div className="form-field">
                    <label>Hold Start Date *</label>
                    <input
                      type="date"
                      className="input"
                      value={holdForm.startDate}
                      onChange={(e) => setHoldForm({ ...holdForm, startDate: e.target.value })}
                      required
                    />
                  </div>
                  <div className="form-field">
                    <label>Expected End Date *</label>
                    <input
                      type="date"
                      className="input"
                      value={holdForm.expectedEndDate}
                      onChange={(e) => setHoldForm({ ...holdForm, expectedEndDate: e.target.value })}
                      required
                    />
                  </div>
                </div>
                <div className="form-field">
                  <label>Notes</label>
                  <input
                    className="input"
                    placeholder="Civil fit-out expected to complete Friday"
                    value={holdForm.notes}
                    onChange={(e) => setHoldForm({ ...holdForm, notes: e.target.value })}
                  />
                </div>
              </>
            )}
          </div>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Save Update'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
