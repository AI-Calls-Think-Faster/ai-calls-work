import { useCallback, useEffect, useMemo, useState } from 'react';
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
import { loginAccount, logoutAccount } from '../api/profileSession';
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

const INITIAL_NOTIFICATIONS: NotificationItem[] = [];

export function useProfile() {
  const [customProfile, setCustomProfile] = useState<DemoProfile | null>(() => readCustomProfile());
  const initial = useMemo(() => readInitialAuth(customProfile), [customProfile]);
  const [authMode, setAuthMode] = useState<AuthMode>(initial.mode);
  const [activeProfileId, setActiveProfileId] = useState<string>(initial.profileId);
  const [watchedItems, setWatchedItems] = useState<WatchHistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>(
    INITIAL_NOTIFICATIONS,
  );
  const [profileCounts, setProfileCounts] = useState<Record<string, number>>({});

  const profiles = useMemo<DemoProfile[]>(
    () => (customProfile ? [...DEMO_PROFILES, customProfile] : DEMO_PROFILES),
    [customProfile],
  );

  const activeProfile = useMemo<DemoProfile | null>(() => {
    if (authMode !== 'authenticated') return null;
    return profiles.find((p) => p.id === activeProfileId) ?? profiles[0];
  }, [authMode, activeProfileId, profiles]);

  const refreshProfileCounts = useCallback(async () => {
    const entries = await Promise.all(
      profiles.map(async (profile) => {
        try {
          const list = await getWatchHistory(profile.id);
          return [profile.id, list.length] as const;
        } catch {
          return [profile.id, 0] as const;
        }
      }),
    );
    setProfileCounts(Object.fromEntries(entries));
  }, [profiles]);

  useEffect(() => {
    void refreshProfileCounts();
  }, [refreshProfileCounts]);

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

  const switchProfile = useCallback(
    (profileId: string) => {
      const target = profiles.find((p) => p.id === profileId);
      if (!target) return;
      setActiveProfileId(target.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', target.id);
    },
    [persistAuth, profiles],
  );

  const loginAs = useCallback(
    (profileId: string) => {
      const target = profiles.find((p) => p.id === profileId);
      if (!target) return;
      setActiveProfileId(target.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', target.id);
      void refreshProfileCounts();
    },
    [persistAuth, profiles, refreshProfileCounts],
  );

  const loginWithCredentials = useCallback(
    async (login: string, password: string): Promise<{ ok: boolean; error?: string }> => {
      const trimmedLogin = login.trim();
      if (!env.useMocks) {
        try {
          const id = await loginAccount(trimmedLogin, password);
          const created = { id, name: trimmedLogin, initial: trimmedLogin[0].toUpperCase(),
                            accent: '#f30745', handle: 'Пользовательский профиль' };
          saveCustomProfile(created);
          setCustomProfile(created);
          setActiveProfileId(id);
          setAuthMode('authenticated');
          persistAuth('authenticated', id);
          return { ok: true };
        } catch {
          return { ok: false, error: 'Не удалось войти. Проверьте email и пароль.' };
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
        loginAs('profile-a');
        return { ok: true };
      }
      if (normalized === 'максим' || normalized === 'maxim') {
        loginAs('profile-b');
        return { ok: true };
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
      setActiveProfileId(created.id);
      setAuthMode('authenticated');
      persistAuth('authenticated', created.id);
      return { ok: true };
    },
    [loginAs, persistAuth],
  );

  const logout = useCallback(() => {
    if (!env.useMocks && customProfile) {
      void logoutAccount().catch(() => undefined);
      setCustomProfile(null);
      window.localStorage.removeItem(CUSTOM_PROFILE_STORAGE_KEY);
    }
    try {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
    } catch {
      // Ignore storage remove errors
    }
    setAuthMode('auth_screen');
  }, [customProfile]);

  const openAuthScreen = useCallback(() => {
    setAuthMode('auth_screen');
  }, []);

  const continueAsGuest = useCallback(() => {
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
    notifications,
    unreadCount,
    switchProfile,
    loginAs,
    loginWithCredentials,
    logout,
    openAuthScreen,
    continueAsGuest,
    addWatched,
    removeWatched,
    markAllRead,
    clearNotifications,
  };
}
