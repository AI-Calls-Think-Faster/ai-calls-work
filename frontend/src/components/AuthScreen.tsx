import { useState, type FormEvent } from 'react';
import type { DemoProfile } from '../api/types';
import type { ThemeMode } from '../hooks/useTheme';
import { ChevronRightIcon, MoonIcon, SunIcon, UserIcon } from './Icons';
import './AuthScreen.css';

interface AuthScreenProps {
  profiles: DemoProfile[];
  profileCounts: Record<string, number>;
  theme: ThemeMode;
  onToggleTheme: () => void;
  onSelectProfile: (profileId: string) => void;
  onLoginWithCredentials: (
    login: string,
    password: string,
  ) => Promise<{ ok: boolean; error?: string }>;
  onContinueGuest: () => void;
}

export function AuthScreen({
  profiles,
  profileCounts,
  theme,
  onToggleTheme,
  onSelectProfile,
  onLoginWithCredentials,
  onContinueGuest,
}: AuthScreenProps) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const res = await onLoginWithCredentials(login, password);
    if (!res.ok) {
      setError(res.error ?? 'Проверьте логин и пароль.');
      return;
    }
    setError(null);
  };

  return (
    <div className="auth-screen">
      <div className="auth-topbar">
        <button
          type="button"
          className="auth-theme-btn"
          onClick={onToggleTheme}
          aria-label={
            theme === 'dark'
              ? 'Переключить на светлую тему'
              : 'Переключить на тёмную тему'
          }
          title={theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}
        >
          {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
        </button>
      </div>

      <main className="auth-card" aria-label="Вход в профиль">
        <h1 className="auth-title">Вход в профиль</h1>
        <p className="auth-subtitle">
          Войдите по логину или выберите демо-профиль — история просмотров сохраняется
          отдельно и исключает уже просмотренные фильмы из подборок.
        </p>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <div className="auth-field">
            <label htmlFor="auth-login-input" className="auth-field-label">
              Логин или email
            </label>
            <input
              id="auth-login-input"
              type="text"
              className="auth-input"
              value={login}
              autoComplete="username"
              placeholder="Например, anna или user@example.ru"
              onChange={(e) => {
                setError(null);
                setLogin(e.target.value);
              }}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="auth-password-input" className="auth-field-label">
              Пароль
            </label>
            <input
              id="auth-password-input"
              type="password"
              className="auth-input"
              value={password}
              autoComplete="current-password"
              placeholder="Минимум 4 символа"
              onChange={(e) => {
                setError(null);
                setPassword(e.target.value);
              }}
            />
          </div>

          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="auth-submit-btn">
            Войти
          </button>
        </form>

        <div className="auth-divider">
          <span>или быстрый вход</span>
        </div>

        <div className="auth-profiles-grid">
          {profiles.map((profile) => {
            const count = profileCounts[profile.id] ?? 0;
            return (
              <button
                key={profile.id}
                type="button"
                className="auth-profile-card"
                onClick={() => onSelectProfile(profile.id)}
              >
                <span
                  className="auth-profile-avatar"
                  style={{ background: profile.accent }}
                  aria-hidden="true"
                >
                  {profile.initial}
                </span>

                <span className="auth-profile-meta">
                  <span className="auth-profile-name">{profile.name}</span>
                  <span className="auth-profile-sub">
                    В истории просмотров: {count}
                  </span>
                </span>

                <ChevronRightIcon className="auth-profile-arrow" />
              </button>
            );
          })}
        </div>

        <button
          type="button"
          className="auth-guest-btn"
          onClick={onContinueGuest}
        >
          <UserIcon />
          <span>Продолжить без входа</span>
        </button>
      </main>
    </div>
  );
}
