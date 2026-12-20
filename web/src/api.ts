export async function api<T = unknown>(url: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(opts.headers || {}),
    },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg =
      (data as { detail?: string; error?: string }).detail ||
      (data as { detail?: string; error?: string }).error ||
      `请求失败 (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export function post<T = unknown>(url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return api<T>(url, { method: 'POST', body: JSON.stringify(body), signal });
}

export function buildVncUrl(password?: string): string {
  // noVNC resolves path relative to /vnc/vnc.html. Force same-origin even if a host was saved.
  const viewer = '/vnc/vnc.html?autoconnect=true&resize=scale&reconnect=true&host=&path=/vnc/websockify';
  // noVNC reads the fragment locally, so the password stays out of HTTP access logs.
  return password ? `${viewer}#password=${encodeURIComponent(password)}` : viewer;
}

export function formatTime(ts?: number | null): string {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  return d.toTimeString().slice(0, 8);
}
