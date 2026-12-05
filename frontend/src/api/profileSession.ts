import { ApiError, apiRequest } from './client';

interface AccessToken {
  access_token: string;
  expires_in: number;
}

interface Session {
  token: string;
  expires: number;
}

type SessionExpiredListener = (profileId: string, status: number) => void;

const tokens = new Map<string, Session>();
const pending = new Map<string, Promise<string>>();
const expiredListeners = new Set<SessionExpiredListener>();
const csrf = { 'X-CSRF-Guard': '1' };

function remember(id: string, access: AccessToken): string {
  tokens.set(id, {
    token: access.access_token,
    expires: Date.now() + access.expires_in * 1000,
  });
  return access.access_token;
}

function emitSessionExpired(profileId: string, status: number): void {
  for (const listener of expiredListeners) {
    listener(profileId, status);
  }
}

export function onSessionExpired(listener: SessionExpiredListener): () => void {
  expiredListeners.add(listener);
  return () => {
    expiredListeners.delete(listener);
  };
}

export function invalidateToken(id: string): void {
  tokens.delete(id);
}

export async function loginAccount(email: string, password: string): Promise<string> {
  const account = email.trim().toLowerCase();
  const access = await apiRequest<AccessToken>('/auth/login', {
    method: 'POST',
    credentials: 'include',
    headers: { ...csrf, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account, password }),
  });
  const id = 'account:' + account;
  remember(id, access);
  return id;
}

export async function registerAccount(email: string, password: string): Promise<string> {
  const account = email.trim().toLowerCase();
  await apiRequest<{ id: string; email: string }>('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account, password }),
  });
  return loginAccount(account, password);
}

export async function requestPasswordReset(email: string): Promise<string> {
  const account = email.trim().toLowerCase();
  const res = await apiRequest<{ message: string }>('/auth/forgot', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account }),
  });
  return res.message;
}

export async function verifyPasswordResetCode(email: string, code: string): Promise<string> {
  const account = email.trim().toLowerCase();
  const res = await apiRequest<{ reset_token: string }>('/auth/reset-code/verify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account, code: code.trim() }),
  });
  return res.reset_token;
}

export async function confirmPasswordReset(
  resetToken: string,
  newPassword: string,
): Promise<void> {
  await apiRequest<null>('/auth/reset-password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reset_token: resetToken, new_password: newPassword }),
  });
  tokens.clear();
}

async function obtainToken(id: string): Promise<string> {
  if (id === 'profile-a' || id === 'profile-b') {
    const access = await apiRequest<AccessToken>(`/demo/profiles/${id}/token`, {
      method: 'POST',
    });
    return remember(id, access);
  }
  if (!id.startsWith('account:')) {
    throw new ApiError('server', 'Войдите в профиль заново.', { status: 401 });
  }
  const access = await apiRequest<AccessToken>('/auth/refresh', {
    method: 'POST',
    credentials: 'include',
    headers: csrf,
  });
  const user = await apiRequest<{ email: string }>('/users/me', {
    headers: { Authorization: 'Bearer ' + access.access_token },
  });
  if (id !== 'account:' + user.email) {
    throw new ApiError('server', 'Войдите в профиль заново.', { status: 401 });
  }
  return remember(id, access);
}

export async function profileHeaders(id?: string | null): Promise<Record<string, string>> {
  if (!id) return {};
  const cached = tokens.get(id);
  if (cached && cached.expires > Date.now() + 5000) {
    return { Authorization: 'Bearer ' + cached.token };
  }
  let promise = pending.get(id);
  if (!promise) {
    promise = obtainToken(id).finally(() => pending.delete(id));
    pending.set(id, promise);
  }
  return { Authorization: 'Bearer ' + (await promise) };
}

export async function ensureProfileSession(id: string): Promise<void> {
  await profileHeaders(id);
}

function mergeHeaders(
  base: HeadersInit | undefined,
  extra: Record<string, string>,
): Headers {
  const merged = new Headers(base);
  for (const [key, value] of Object.entries(extra)) {
    merged.set(key, value);
  }
  return merged;
}

function isAuthStatus(err: unknown): err is ApiError & { status: 401 | 403 | 404 } {
  return (
    err instanceof ApiError &&
    (err.status === 401 || err.status === 403 || err.status === 404)
  );
}

export async function authorizedRequest<T>(
  profileId: string | null | undefined,
  path: string,
  options: RequestInit = {},
  authOptions?: { optionalAuth?: boolean },
): Promise<T> {
  if (!profileId) {
    return apiRequest<T>(path, options);
  }

  let authHeaders: Record<string, string>;
  try {
    authHeaders = await profileHeaders(profileId);
  } catch (err) {
    if (isAuthStatus(err)) {
      emitSessionExpired(profileId, err.status);
      if (authOptions?.optionalAuth) {
        return apiRequest<T>(path, options);
      }
    }
    throw err;
  }

  try {
    return await apiRequest<T>(path, {
      ...options,
      headers: mergeHeaders(options.headers, authHeaders),
    });
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401)) {
      throw err;
    }

    invalidateToken(profileId);
    try {
      const freshAuth = await profileHeaders(profileId);
      return await apiRequest<T>(path, {
        ...options,
        headers: mergeHeaders(options.headers, freshAuth),
      });
    } catch (retryErr) {
      if (isAuthStatus(retryErr)) {
        emitSessionExpired(profileId, retryErr.status);
        if (authOptions?.optionalAuth) {
          return apiRequest<T>(path, options);
        }
      }
      throw retryErr;
    }
  }
}

export async function logoutAccount(): Promise<void> {
  tokens.clear();
  try {
    await apiRequest('/auth/logout', {
      method: 'POST',
      credentials: 'include',
      headers: csrf,
    });
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
      return;
    }
    throw err;
  }
}
