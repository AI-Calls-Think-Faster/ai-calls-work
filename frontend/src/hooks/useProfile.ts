import { useCallback, useEffect, useMemo, useState } from 'react';
import { isValidDemoPresetKey } from '../api/mock/mockSearch';
import { ApiError } from '../api/client';
import {
  confirmPasswordReset,
  ensureProfileSession,
  loginAccount,
  logoutAccount,
  onSessionExpired,
  registerAccount,
  requestPasswordReset,
  verifyPasswordResetCode,
} from '../api/profileSession';
import type {
  CatalogItem,
  CatalogTable,
  DemoProfile,
  WatchHistoryEntry,
} from '../api/types';
import {
  addToWatchHistory,
  getWatchHistory,
  removeFromWatchHistory,
} from '../api/watchHistory';
import { env } from '../config/env';
import { itemKey } from '../utils/keys';

export const DEMO_PROFILES: DemoProfile[] = [
  {
    id: 'profile-a',
    name: 'Анна',
    initial: 'А',
    accent: '#00bf4c',
    handle: 'Профиль 1 · «Брат» и «1+1» в истории',
  },
  {
    id: 'profile-b',
    name: 'Максим',
    initial: 'М',
    accent: '#f30745',
    handle: 'Профиль 2 · чистый список',
  },
];

export type AuthMode = 'authenticated' | 'guest' | 'auth_screen';

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  time: string;
  read: boolean;
}

const AUTH_STORAGE_KEY = 'ivi-ai-auth-v2';
const CUSTOM_PROFILE_STORAGE_KEY = 'ivi-ai-custom-profile-v1';
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface PersistedAuth {
  mode: 'authenticated' | 'guest';
  profileId: string;
}

function readCustomProfile(): DemoProfile | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(CUSTOM_PROFILE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DemoProfile;
    if (parsed && parsed.id && parsed.name && (env.useMocks || parsed.id.startsWith('account:'))) {
      return parsed;
    }
  } catch {
    // Ignore storage read errors
  }
  return null;
}

function saveCustomProfile(profile: DemoProfile): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(CUSTOM_PROFILE_STORAGE_KEY, JSON.stringify(profile));
  } catch {
    // Ignore storage write errors
  }
}

function readInitialAuth(customProfile: DemoProfile | null): { mode: AuthMode; profileId: string } {
  if (typeof window === 'undefined') {
    return { mode: 'auth_screen', profileId: DEMO_PROFILES[0].id };
  }
  if (env.useMocks) {
    const demo = new URLSearchParams(window.location.search).get('demo');
    if (isValidDemoPresetKey(demo)) {
      return { mode: 'guest', profileId: DEMO_PROFILES[0].id };
    }
  }
  const available = customProfile ? [...DEMO_PROFILES, customProfile] : DEMO_PROFILES;
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as PersistedAuth;
      if (parsed.mode === 'guest') {
        return { mode: 'guest', profileId: DEMO_PROFILES[0].id };
      }
      if (
        parsed.mode === 'authenticated' &&
        available.some((p) => p.id === parsed.profileId)
      ) {
        return { mode: 'authenticated', profileId: parsed.profileId };
      }
    }
  } catch {
    // Ignore storage read errors
  }
  return { mode: 'auth_screen', profileId: DEMO_PROFILES[0].id };
}

function validateNewPassword(password: string): string | null {
  if (password.length < 15) {
    return 'Пароль должен содержать минимум 15 символов.';
  }
  if (password.length > 128) {
    return 'Пароль не должен превышать 128 символов.';
  }
  return null;
}

const INITIAL_NOTIFICATIONS: NotificationItem[] = [];

export function useProfile() {
  const [customProfile, setCustomProfile] = useState<DemoProfile | null>(() => readCustomProfile());
  const initial = useMemo(() => readInitialAuth(customProfile), [customProfile]);
  const [authMode, setAuthMode] = useState<AuthMode>(initial.mode);
  const [activeProfileId, setActiveProfileId] = useState<string>(initial.profileId);
  const [demoAvailable, setDemoAvailable] = useState(true);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [watchedItems, setWatchedItems] = useState<WatchHistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>(
    INITIAL_NOTIFICATIONS,
  );
  const [profileCounts, setProfileCounts] = useState<Record<string, number>>({});

  const profiles = useMemo<DemoProfile[]>(() => {
    const base = env.useMocks || demoAvailable ? DEMO_PROFILES : [];
    return customProfile ? [...base, customProfile] : base;
  }, [customProfile, demoAvailable]);

  const activeProfile = useMemo<DemoProfile | null>(() => {
    if (authMode !== 'authenticated') return null;
    return profiles.find((p) => p.id === activeProfileId) ?? profiles[0] ?? null;
  }, [authMode, activeProfileId, profiles]);

  const clearAuthNotice = useCallback(() => {
    setAuthNotice(null);
  }, []);

  const refreshProfileCounts = useCallback(async () => {
    if (!env.useMocks && !demoAvailable) {
      return;
    }
    const targetProfiles = env.useMocks ? profiles : DEMO_PROFILES;
    const entries = await Promise.all(
      targetProfiles.map(async (profile) => {
        try {
          const list = await getWatchHistory(profile.id);
          return [profile.id, list.length] as const;
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            setDemoAvailable(false);
          }
          return [profile.id, 0] as const;
        }
      }),
    );
    setProfileCounts((prev) => ({ ...prev, ...Object.fromEntries(entries) }));
  }, [demoAvailable, profiles]);

  useEffect(() => {
    void refreshProfileCounts();
  }, [refreshProfileCounts]);

  useEffect(() => {
    return onSessionExpired((expiredId, status) => {
      if ((expiredId === 'profile-a' || expiredId === 'profile-b') && status === 404) {
        setDemoAvailable(false);
      }

      if (authMode === 'authenticated' && activeProfile?.id === expiredId) {
        try {
          window.localStorage.removeItem(AUTH_STORAGE_KEY);
          if (expiredId.startsWith('account:')) {
            window.localStorage.removeItem(CUSTOM_PROFILE_STORAGE_KEY);
            setCustomProfile(null);
          }
        } catch {
          // Ignore storage remove errors
        }
        setAuthNotice(
          status === 404
            ? 'Демо-профили отключены на сервере. Войдите по email или продолжите без входа.'
            : 'Сессия истекла. Войдите снова или продолжите без входа.',
        );
        setAuthMode('auth_screen');
      }
    });
  }, [activeProfile?.id, authMode]);

  useEffect(() => {
    if (authMode !== 'authenticated' || !activeProfile) {
      setWatchedItems([]);
      return;
    }

    const controller = new AbortController();
    setHistoryLoading(true);
    getWatchHistory(activeProfile.id, controller.signal)
      .then((list) => {
        if (!controller.signal.aborted) {
          setWatchedItems(list);
          setProfileCounts((prev) => ({
            ...prev,
            [activeProfile.id]: list.length,
          }));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setWatchedItems([]);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setHistoryLoading(false);
        }
      });

    return () => controller.abort();
  }, [authMode, activeProfile]);

  const persistAuth = useCallback(
    (mode: 'authenticated' | 'guest', profileId: string) => {
      try {
        window.localStorage.setItem(
          AUTH_STORAGE_KEY,
          JSON.stringify({ mode, profileId }),
        );
      } catch {
        // Ignore storage write errors
      }
    },
    [],
  );

  const activateProfile = useCallback(
    async (profileId: string): Promise<{ ok: boolean; error?: string }> => {
      const target = profiles.find((p) => p.id === profileId);
      if (!target) {
        return { ok: false, error: 'Выбранный профиль недоступен.' };
      }

      if (!env.useMocks) {
        try {
          await ensureProfileSession(target.id);
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            setDemoAvailable(false);
            return {
              ok: false,
              error: 'Демо-профили отключены на сервере. Войдите по email или продолжите без входа.',
            };
          }
          return {
            ok: false,
            error:
              err instanceof ApiError
                ? err.message
                : 'Не удалось активировать профиль на сервере.',
          };
        }
      }

      setAuthNotice(null);
      setActiveProfileId(target.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', target.id);
      return { ok: true };
    },
    [persistAuth, profiles],
  );

  const switchProfile = useCallback(
    async (profileId: string) => {
      await activateProfile(profileId);
    },
    [activateProfile],
  );

  const loginAs = useCallback(
    async (profileId: string): Promise<{ ok: boolean; error?: string }> => {
      const res = await activateProfile(profileId);
      if (res.ok) {
        void refreshProfileCounts();
      }
      return res;
    },
    [activateProfile, refreshProfileCounts],
  );

  const loginWithCredentials = useCallback(
    async (login: string, password: string): Promise<{ ok: boolean; error?: string }> => {
      const trimmedLogin = login.trim();
      if (!env.useMocks) {
        if (!EMAIL_RE.test(trimmedLogin)) {
          return { ok: false, error: 'Введите корректный email.' };
        }
        if (!password) {
          return { ok: false, error: 'Введите пароль.' };
        }
        try {
          const normalized = trimmedLogin.toLowerCase();
          const id = await loginAccount(normalized, password);
          const created: DemoProfile = {
            id,
            name: normalized,
            initial: normalized[0].toUpperCase(),
            accent: '#f30745',
            handle: 'Пользовательский профиль',
          };
          saveCustomProfile(created);
          setCustomProfile(created);
          setAuthNotice(null);
          setActiveProfileId(id);
          setAuthMode('authenticated');
          persistAuth('authenticated', id);
          return { ok: true };
        } catch (err) {
          return {
            ok: false,
            error:
              err instanceof ApiError
                ? err.message
                : 'Не удалось войти. Проверьте email и пароль.',
          };
        }
      }

      if (trimmedLogin.length < 2) {
        return { ok: false, error: 'Введите логин или email (минимум 2 символа).' };
      }
      if (password.length < 4) {
        return { ok: false, error: 'Введите пароль (минимум 4 символа).' };
      }

      const normalized = trimmedLogin.toLowerCase();
      if (normalized === 'анна' || normalized === 'anna') {
        return loginAs('profile-a');
      }
      if (normalized === 'максим' || normalized === 'maxim') {
        return loginAs('profile-b');
      }

      const slug = normalized.replace(/[^a-zа-яё0-9]+/gi, '-').replace(/^-|-$/g, '') || 'user';
      const created: DemoProfile = {
        id: `custom-${slug}`,
        name: trimmedLogin,
        initial: trimmedLogin[0].toUpperCase(),
        accent: '#f30745',
        handle: 'Пользовательский профиль',
      };
      saveCustomProfile(created);
      setCustomProfile(created);
      setAuthNotice(null);
      setActiveProfileId(created.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', created.id);
      return { ok: true };
    },
    [loginAs, persistAuth],
  );

  const registerWithCredentials = useCallback(
    async (email: string, password: string): Promise<{ ok: boolean; error?: string }> => {
      const normalized = email.trim().toLowerCase();
      if (!EMAIL_RE.test(normalized)) {
        return { ok: false, error: 'Введите корректный email.' };
      }
      const passwordError = validateNewPassword(password);
      if (passwordError) {
        return { ok: false, error: passwordError };
      }

      if (!env.useMocks) {
        try {
          const id = await registerAccount(normalized, password);
          const created: DemoProfile = {
            id,
            name: normalized,
            initial: normalized[0].toUpperCase(),
            accent: '#f30745',
            handle: 'Пользовательский профиль',
          };
          saveCustomProfile(created);
          setCustomProfile(created);
          setAuthNotice(null);
          setActiveProfileId(id);
          setAuthMode('authenticated');
          persistAuth('authenticated', id);
          return { ok: true };
        } catch (err) {
          return {
            ok: false,
            error:
              err instanceof ApiError
                ? err.message
                : 'Не удалось завершить регистрацию.',
          };
        }
      }

      const created: DemoProfile = {
        id: `account:${normalized}`,
        name: normalized,
        initial: normalized[0].toUpperCase(),
        accent: '#f30745',
        handle: 'Пользовательский профиль',
      };
      saveCustomProfile(created);
      setCustomProfile(created);
      setAuthNotice(null);
      setActiveProfileId(created.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', created.id);
      return { ok: true };
    },
    [persistAuth],
  );

  const requestResetCode = useCallback(
    async (email: string): Promise<{ ok: boolean; message?: string; error?: string }> => {
      const normalized = email.trim().toLowerCase();
      if (!EMAIL_RE.test(normalized)) {
        return { ok: false, error: 'Введите корректный email.' };
      }
      if (env.useMocks) {
        return {
          ok: true,
          message: 'Если аккаунт существует, инструкция по восстановлению будет отправлена',
        };
      }
      try {
        const message = await requestPasswordReset(normalized);
        return { ok: true, message };
      } catch (err) {
        return {
          ok: false,
          error:
            err instanceof ApiError
              ? err.message
              : 'Не удалось отправить запрос на восстановление пароля.',
        };
      }
    },
    [],
  );

  const verifyResetCode = useCallback(
    async (
      email: string,
      code: string,
    ): Promise<{ ok: boolean; resetToken?: string; error?: string }> => {
      const normalized = email.trim().toLowerCase();
      const trimmedCode = code.trim();
      if (!EMAIL_RE.test(normalized)) {
        return { ok: false, error: 'Введите корректный email.' };
      }
      if (!/^\d{6}$/.test(trimmedCode)) {
        return { ok: false, error: 'Код подтверждения должен состоять из 6 цифр.' };
      }
      if (env.useMocks) {
        return { ok: true, resetToken: 'mock-reset-token' };
      }
      try {
        const resetToken = await verifyPasswordResetCode(normalized, trimmedCode);
        return { ok: true, resetToken };
      } catch (err) {
        return {
          ok: false,
          error:
            err instanceof ApiError
              ? err.message
              : 'Не удалось проверить код подтверждения.',
        };
      }
    },
    [],
  );

  const completePasswordReset = useCallback(
    async (resetToken: string, newPassword: string): Promise<{ ok: boolean; error?: string }> => {
      const passwordError = validateNewPassword(newPassword);
      if (passwordError) {
        return { ok: false, error: passwordError };
      }
      if (env.useMocks) {
        return { ok: true };
      }
      try {
        await confirmPasswordReset(resetToken, newPassword);
        return { ok: true };
      } catch (err) {
        return {
          ok: false,
          error:
            err instanceof ApiError
              ? err.message
              : 'Не удалось обновить пароль.',
        };
      }
    },
    [],
  );

  const logout = useCallback(() => {
    if (!env.useMocks && customProfile) {
      void logoutAccount().catch(() => undefined);
      setCustomProfile(null);
      try {
        window.localStorage.removeItem(CUSTOM_PROFILE_STORAGE_KEY);
      } catch {
        // Ignore storage remove errors
      }
    }
    try {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
    } catch {
      // Ignore storage remove errors
    }
    setAuthNotice(null);
    setAuthMode('auth_screen');
  }, [customProfile]);

  const openAuthScreen = useCallback(() => {
    setAuthNotice(null);
    setAuthMode('auth_screen');
  }, []);

  const continueAsGuest = useCallback(() => {
    setAuthNotice(null);
    setAuthMode('guest');
    persistAuth('guest', activeProfileId);
  }, [activeProfileId, persistAuth]);

  const addWatched = useCallback(
    async (item: CatalogItem) => {
      if (!activeProfile) return;
      const updated = await addToWatchHistory(activeProfile.id, item);
      setWatchedItems(updated);
      setProfileCounts((prev) => ({
        ...prev,
        [activeProfile.id]: updated.length,
      }));
    },
    [activeProfile],
  );

  const removeWatched = useCallback(
    async (table: CatalogTable, id: number) => {
      if (!activeProfile) return;
      const updated = await removeFromWatchHistory(activeProfile.id, table, id);
      setWatchedItems(updated);
      setProfileCounts((prev) => ({
        ...prev,
        [activeProfile.id]: updated.length,
      }));
    },
    [activeProfile],
  );

  const watchedKeys = useMemo(
    () => watchedItems.map((entry) => itemKey(entry)),
    [watchedItems],
  );

  const unreadCount = useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications],
  );

  const markAllRead = useCallback(() => {
    setNotifications((prev) => prev.map((item) => ({ ...item, read: true })));
  }, []);

  const clearNotifications = useCallback(() => {
    setNotifications([]);
  }, []);

  return {
    authMode,
    activeProfile,
    profiles,
    profileCounts,
    watchedItems,
    watchedKeys,
    historyLoading,
    authNotice,
    clearAuthNotice,
    notifications,
    unreadCount,
    switchProfile,
    loginAs,
    loginWithCredentials,
    registerWithCredentials,
    requestResetCode,
    verifyResetCode,
    completePasswordReset,
    logout,
    openAuthScreen,
    continueAsGuest,
    addWatched,
    removeWatched,
    markAllRead,
    clearNotifications,
  };
}
