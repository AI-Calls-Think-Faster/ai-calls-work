import { ApiError, apiRequest } from './client';

interface AccessToken { access_token: string; expires_in: number }
interface Session { token: string; expires: number }
const tokens = new Map<string, Session>();
const pending = new Map<string, Promise<string>>();
const csrf = { 'X-CSRF-Guard': '1' };

function remember(id: string, access: AccessToken): string {
  tokens.set(id, { token: access.access_token, expires: Date.now() + access.expires_in * 1000 });
  return access.access_token;
}

export async function loginAccount(email: string, password: string): Promise<string> {
  const account = email.trim().toLowerCase();
  const access = await apiRequest<AccessToken>('/auth/login', {
    method: 'POST', credentials: 'include', headers: { ...csrf, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account, password }),
  });
  const id = 'account:' + account;
  remember(id, access);
  return id;
}

async function obtainToken(id: string): Promise<string> {
  if (id === 'profile-a' || id === 'profile-b') {
    const access = await apiRequest<AccessToken>(`/demo/profiles/${id}/token`, { method: 'POST' });
    return remember(id, access);
  }
  if (!id.startsWith('account:')) throw new ApiError('server', 'Войдите в профиль заново.');
  const access = await apiRequest<AccessToken>('/auth/refresh', {
    method: 'POST', credentials: 'include', headers: csrf,
  });
  const user = await apiRequest<{ email: string }>('/users/me', {
    headers: { Authorization: 'Bearer ' + access.access_token },
  });
  if (id !== 'account:' + user.email) throw new ApiError('server', 'Войдите в профиль заново.');
  return remember(id, access);
}

export async function profileHeaders(id?: string | null): Promise<Record<string, string>> {
  if (!id) return {};
  const cached = tokens.get(id);
  if (cached && cached.expires > Date.now() + 5000) return { Authorization: 'Bearer ' + cached.token };
  let promise = pending.get(id);
  if (!promise) {
    promise = obtainToken(id).finally(() => pending.delete(id));
    pending.set(id, promise);
  }
  return { Authorization: 'Bearer ' + await promise };
}

export async function logoutAccount(): Promise<void> {
  tokens.clear();
  await apiRequest('/auth/logout', { method: 'POST', credentials: 'include', headers: csrf });
}
