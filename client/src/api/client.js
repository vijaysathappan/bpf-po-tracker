const TOKEN_KEY = 'bpf_tracker_token';

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

function handleUnauthorized(path) {
  if (path.startsWith('/api/auth/request-otp') || path.startsWith('/api/auth/verify-otp')) {
    return;
  }
  setStoredToken('');
  window.dispatchEvent(new CustomEvent('bpf-unauthorized'));
}

export async function apiRequest(path, { method = 'GET', body, token } = {}) {
  const authToken = token !== undefined ? token : getStoredToken();
  const headers = { 'Content-Type': 'application/json' };
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }

  const res = await fetch(path, {
    method,
    headers,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401) {
      handleUnauthorized(path);
    }
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.status = res.status;
    err.details = data;
    throw err;
  }
  return data;
}

export async function apiUpload(path, formData) {
  const authToken = getStoredToken();
  const headers = {};
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const res = await fetch(path, {
    method: 'POST',
    headers,
    body: formData,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401) {
      handleUnauthorized(path);
    }
    const err = new Error(data.error || `Upload failed (${res.status})`);
    err.status = res.status;
    err.details = data;
    throw err;
  }
  return data;
}
