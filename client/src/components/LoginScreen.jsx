import React, { useState } from 'react';
import { ShieldCheck, Mail, KeyRound, ArrowRight, CheckCircle2, Lock } from 'lucide-react';
import { apiRequest } from '../api/client.js';

const WORKSPACE_PROFILES = [
  { email: 'vimal@bipolarfactory.com', role: 'Admin', note: 'Full platform & rates' },
  { email: 'dispatch@bipolarfactory.com', role: 'Operations', note: 'Dispatch & rollout' },
  { email: 'support@bipolarfactory.com', role: 'Support', note: 'Install & handover' },
  { email: 'accounts@bipolarfactory.com', role: 'Accounts', note: 'Zoho billing & payments' },
  { email: 'leadership@bipolarfactory.com', role: 'Management', note: 'Executive insights' },
];

export function LoginScreen({ onAuthenticated }) {
  const [step, setStep] = useState('email'); // 'email' | 'otp'
  const [email, setEmail] = useState('vimal@bipolarfactory.com');
  const [otp, setOtp] = useState('');
  const [otpHint, setOtpHint] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function handleRequestOtp(e) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await apiRequest('/api/auth/request-otp', {
        method: 'POST',
        body: { email },
        token: '',
      });
      setOtpHint(res.devOtpPreview || '');
      setOtp(res.devOtpPreview || '');
      setStep('otp');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyOtp(e) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await apiRequest('/api/auth/verify-otp', {
        method: 'POST',
        body: { email, otp },
        token: '',
      });
      onAuthenticated(res.token, res.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-page">
      <section className="login-showcase">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 36 }}>
            <div className="brand-mark">
              <img src="/bpf-logo.png" alt="Bipolar Factory logo" />
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700 }}>Bipolar Factory</div>
              <div style={{ fontSize: 12, color: '#93c5fd' }}>Order-to-Cash &amp; Store Rollout Platform</div>
            </div>
          </div>

          <h2 style={{ fontSize: 34, lineHeight: 1.16, fontWeight: 800, margin: '0 0 16px', letterSpacing: '-0.03em' }}>
            One unified record from Purchase Order to Final Settlement.
          </h2>
          <p style={{ color: 'rgba(224, 242, 254, 0.86)', fontSize: 15, maxWidth: 480, margin: '0 0 28px' }}>
            Coordinate hardware dispatches, store installations, signed completion handovers, Zoho Books invoicing, and client settlements from one workspace.
          </p>

          <div style={{ display: 'grid', gap: 14, maxWidth: 460 }}>
            {[
              'Authorized @bipolarfactory.com & @gmail.com Email-OTP access control with audit trails',
              'Unified serial & courier docket tracking with automated store rollout visibility',
              'Automated multi-store billing packets, approvals, and payment reconciliation',
            ].map((item) => (
              <div key={item} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, color: '#e2e8f0' }}>
                <CheckCircle2 size={18} style={{ color: '#2dd4bf', marginTop: 2, flexShrink: 0 }} />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div style={{ fontSize: 12, color: '#93c5fd', borderTop: '1px solid rgba(255,255,255,0.14)', paddingTop: 18 }}>
          Bipolar Factory Retail Telemetry · Internal Operations Suite
        </div>
      </section>

      <section className="login-form-pane">
        <div className="login-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
            <span className="badge badge-indigo">
              <ShieldCheck size={14} /> Corporate SSO · Email OTP
            </span>
          </div>

          <h1 style={{ margin: '10px 0 6px', fontSize: 23, fontWeight: 800, letterSpacing: '-0.02em' }}>
            Sign in to BPF Workspace
          </h1>
          <p style={{ margin: '0 0 22px', fontSize: 13, color: 'var(--text-muted)' }}>
            Enter your authorized <span className="mono">@bipolarfactory.com</span> or <span className="mono">@gmail.com</span> address to receive a one-time passcode.
          </p>

          {error && <div className="alert-box alert-error">{error}</div>}

          {step === 'email' ? (
            <form onSubmit={handleRequestOtp}>
              <div className="form-field" style={{ marginBottom: 16 }}>
                <label htmlFor="login-email">Work / Authorized Email</label>
                <div style={{ position: 'relative' }}>
                  <Mail
                    size={16}
                    style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }}
                  />
                  <input
                    id="login-email"
                    type="email"
                    className="input"
                    style={{ width: '100%', paddingLeft: 38 }}
                    placeholder="name@bipolarfactory.com or name@gmail.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>
              </div>

              <button type="submit" className="btn btn-primary" style={{ width: '100%', height: 42 }} disabled={loading}>
                {loading ? 'Sending Verification Code...' : 'Continue with Email OTP'}
                <ArrowRight size={16} />
              </button>
            </form>
          ) : (
            <form onSubmit={handleVerifyOtp}>
              {otpHint && (
                <div className="alert-box alert-info">
                  <strong>Verification Code Dispatched:</strong>{' '}
                  <span className="mono" style={{ fontWeight: 700, fontSize: 15 }}>{otpHint}</span>
                </div>
              )}

              <div className="form-field" style={{ marginBottom: 16 }}>
                <label htmlFor="login-otp">6-Digit OTP for {email}</label>
                <div style={{ position: 'relative' }}>
                  <KeyRound
                    size={16}
                    style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }}
                  />
                  <input
                    id="login-otp"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    className="input mono"
                    style={{ width: '100%', paddingLeft: 38, letterSpacing: '0.2em', fontWeight: 700 }}
                    placeholder="000000"
                    value={otp}
                    onChange={(e) => setOtp(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div style={{ display: 'flex', gap: 10 }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setStep('email');
                    setError('');
                  }}
                >
                  Change Email
                </button>
                <button type="submit" className="btn btn-primary" style={{ flex: 1, height: 42 }} disabled={loading}>
                  <Lock size={15} />
                  {loading ? 'Verifying...' : 'Verify & Sign In'}
                </button>
              </div>
            </form>
          )}

          <div style={{ marginTop: 24, paddingTop: 18, borderTop: '1px solid var(--border-light)' }}>
            <div style={{ fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-muted)' }}>
              Team Directory Quick Fill
            </div>
            <div className="role-chip-grid">
              {WORKSPACE_PROFILES.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  className="role-chip"
                  onClick={() => {
                    setEmail(acc.email);
                    setStep('email');
                    setError('');
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-primary)' }}>{acc.role}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{acc.note}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
