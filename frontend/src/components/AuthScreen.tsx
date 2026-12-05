import { useState, type FormEvent } from 'react';
import type { DemoProfile } from '../api/types';
import { env } from '../config/env';
import type { ThemeMode } from '../hooks/useTheme';
import { avatarBackground } from '../utils/profileColor';
import { ChevronRightIcon, MoonIcon, SunIcon, UserIcon } from './Icons';
import './AuthScreen.css';

type AuthTab = 'login' | 'register' | 'forgot';
type ForgotStep = 'email' | 'code' | 'password';

interface AuthScreenProps {
  profiles: DemoProfile[];
  profileCounts: Record<string, number>;
  authNotice: string | null;
  theme: ThemeMode;
  onToggleTheme: () => void;
  onClearNotice: () => void;
  onSelectProfile: (profileId: string) => Promise<{ ok: boolean; error?: string }>;
  onLoginWithCredentials: (
    login: string,
    password: string,
  ) => Promise<{ ok: boolean; error?: string }>;
  onRegisterWithCredentials: (
    email: string,
    password: string,
  ) => Promise<{ ok: boolean; error?: string }>;
  onRequestResetCode: (
    email: string,
  ) => Promise<{ ok: boolean; message?: string; error?: string }>;
  onVerifyResetCode: (
    email: string,
    code: string,
  ) => Promise<{ ok: boolean; resetToken?: string; error?: string }>;
  onCompletePasswordReset: (
    resetToken: string,
    newPassword: string,
  ) => Promise<{ ok: boolean; error?: string }>;
  onContinueGuest: () => void;
}

export function AuthScreen({
  profiles,
  profileCounts,
  authNotice,
  theme,
  onToggleTheme,
  onClearNotice,
  onSelectProfile,
  onLoginWithCredentials,
  onRegisterWithCredentials,
  onRequestResetCode,
  onVerifyResetCode,
  onCompletePasswordReset,
  onContinueGuest,
}: AuthScreenProps) {
  const [tab, setTab] = useState<AuthTab>('login');
  const [forgotStep, setForgotStep] = useState<ForgotStep>('email');

  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [resetEmail, setResetEmail] = useState('');
  const [resetCode, setResetCode] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const resetMessages = () => {
    setError(null);
    setSuccessMessage(null);
    onClearNotice();
  };

  const switchTab = (next: AuthTab) => {
    resetMessages();
    setTab(next);
    if (next === 'forgot') {
      setForgotStep('email');
      if (!resetEmail && login.includes('@')) {
        setResetEmail(login.trim());
      }
    }
  };

  const handleLoginSubmit = async (e: FormEvent) => {
    e.preventDefault();
    resetMessages();
    setSubmitting(true);
    try {
      const res = await onLoginWithCredentials(login, password);
      if (!res.ok) {
        setError(res.error ?? 'Проверьте email и пароль.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterSubmit = async (e: FormEvent) => {
    e.preventDefault();
    resetMessages();
    if (password !== confirmPassword) {
      setError('Пароли не совпадают.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await onRegisterWithCredentials(login, password);
      if (!res.ok) {
        setError(res.error ?? 'Не удалось завершить регистрацию.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgotSubmit = async (e: FormEvent) => {
    e.preventDefault();
    resetMessages();
    setSubmitting(true);
    try {
      if (forgotStep === 'email') {
        const res = await onRequestResetCode(resetEmail);
        if (!res.ok) {
          setError(res.error ?? 'Не удалось отправить код восстановления.');
          return;
        }
        setSuccessMessage(
          res.message ?? 'Если аккаунт существует, инструкция по восстановлению будет отправлена.',
        );
        setForgotStep('code');
        return;
      }

      if (forgotStep === 'code') {
        const res = await onVerifyResetCode(resetEmail, resetCode);
        if (!res.ok || !res.resetToken) {
          setError(res.error ?? 'Код подтверждения недействителен.');
          return;
        }
        setResetToken(res.resetToken);
        setForgotStep('password');
        return;
      }

      if (newPassword !== confirmNewPassword) {
        setError('Пароли не совпадают.');
        return;
      }
      const res = await onCompletePasswordReset(resetToken, newPassword);
      if (!res.ok) {
        setError(res.error ?? 'Не удалось изменить пароль.');
        return;
      }

      setLogin(resetEmail.trim().toLowerCase());
      setPassword('');
      setResetCode('');
      setResetToken('');
      setNewPassword('');
      setConfirmNewPassword('');
      setTab('login');
      setForgotStep('email');
      setSuccessMessage('Пароль успешно изменён. Войдите с новым паролем.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendCode = async () => {
    resetMessages();
    setSubmitting(true);
    try {
      const res = await onRequestResetCode(resetEmail);
      if (!res.ok) {
        setError(res.error ?? 'Не удалось отправить код повторно.');
        return;
      }
      setSuccessMessage(res.message ?? 'Повторный запрос отправлен.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectDemo = async (profileId: string) => {
    resetMessages();
    setSubmitting(true);
    try {
      const res = await onSelectProfile(profileId);
      if (!res.ok) {
        setError(res.error ?? 'Не удалось войти в профиль.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const headingTitle =
    tab === 'register'
      ? 'Регистрация'
      : tab === 'forgot'
        ? 'Восстановление пароля'
        : 'Вход в профиль';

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

      <main className="auth-card" aria-label={headingTitle}>
        <div className="auth-account">
          <img src="/favicon.svg" alt="Иви" width="40" height="40" />
          <h1 className="auth-title">{headingTitle}</h1>
          <p className="auth-subtitle">
            {tab === 'forgot'
              ? 'Укажите email, получите 6-значный код и задайте новый пароль от 15 символов.'
              : 'Войдите или выберите профиль — история просмотров сохраняется отдельно и исключает уже просмотренные фильмы из подборок.'}
          </p>

          {tab === 'forgot' ? (
            <button
              type="button"
              className="auth-link-btn auth-back-link"
              onClick={() => switchTab('login')}
              disabled={submitting}
            >
              ← Назад ко входу
            </button>
          ) : (
            <div className="auth-tabs" role="tablist" aria-label="Режим авторизации">
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'login'}
                className={`auth-tab-btn ${tab === 'login' ? 'auth-tab-btn--active' : ''}`}
                onClick={() => switchTab('login')}
                disabled={submitting}
              >
                Вход
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'register'}
                className={`auth-tab-btn ${tab === 'register' ? 'auth-tab-btn--active' : ''}`}
                onClick={() => switchTab('register')}
                disabled={submitting}
              >
                Регистрация
              </button>
            </div>
          )}

          {authNotice && (
            <p className="auth-notice" role="status">
              {authNotice}
            </p>
          )}

          {successMessage && (
            <p className="auth-success" role="status">
              {successMessage}
            </p>
          )}

          {tab === 'login' && (
            <form className="auth-form" onSubmit={handleLoginSubmit} noValidate>
              <div className="auth-field">
                <label htmlFor="auth-login-input" className="auth-field-label">
                  {env.useMocks ? 'Email или демо-логин' : 'Email'}
                </label>
                <input
                  id="auth-login-input"
                  type={env.useMocks ? 'text' : 'email'}
                  className="auth-input"
                  value={login}
                  autoComplete="username"
                  placeholder={
                    env.useMocks ? 'Например, anna или viewer@example.com' : 'viewer@example.com'
                  }
                  onChange={(e) => {
                    resetMessages();
                    setLogin(e.target.value);
                  }}
                />
              </div>

              <div className="auth-field">
                <div className="auth-field-row">
                  <label htmlFor="auth-password-input" className="auth-field-label">
                    Пароль
                  </label>
                  <button
                    type="button"
                    className="auth-link-btn"
                    onClick={() => switchTab('forgot')}
                    disabled={submitting}
                  >
                    Забыли пароль?
                  </button>
                </div>
                <input
                  id="auth-password-input"
                  type="password"
                  className="auth-input"
                  value={password}
                  autoComplete="current-password"
                  placeholder="Введите пароль"
                  onChange={(e) => {
                    resetMessages();
                    setPassword(e.target.value);
                  }}
                />
              </div>

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <button type="submit" className="auth-submit-btn" disabled={submitting}>
                {submitting ? 'Входим…' : 'Войти'}
              </button>
            </form>
          )}

          {tab === 'register' && (
            <form className="auth-form" onSubmit={handleRegisterSubmit} noValidate>
              <div className="auth-field">
                <label htmlFor="auth-reg-email" className="auth-field-label">
                  Email
                </label>
                <input
                  id="auth-reg-email"
                  type="email"
                  className="auth-input"
                  value={login}
                  autoComplete="email"
                  placeholder="viewer@example.com"
                  onChange={(e) => {
                    resetMessages();
                    setLogin(e.target.value);
                  }}
                />
              </div>

              <div className="auth-field">
                <label htmlFor="auth-reg-password" className="auth-field-label">
                  Пароль (от 15 до 128 символов)
                </label>
                <input
                  id="auth-reg-password"
                  type="password"
                  className="auth-input"
                  value={password}
                  minLength={15}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Минимум 15 символов"
                  onChange={(e) => {
                    resetMessages();
                    setPassword(e.target.value);
                  }}
                />
              </div>

              <div className="auth-field">
                <label htmlFor="auth-reg-confirm" className="auth-field-label">
                  Повторите пароль
                </label>
                <input
                  id="auth-reg-confirm"
                  type="password"
                  className="auth-input"
                  value={confirmPassword}
                  minLength={15}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Повторите пароль"
                  onChange={(e) => {
                    resetMessages();
                    setConfirmPassword(e.target.value);
                  }}
                />
              </div>

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <button type="submit" className="auth-submit-btn" disabled={submitting}>
                {submitting ? 'Создаём аккаунт…' : 'Зарегистрироваться и войти'}
              </button>
            </form>
          )}

          {tab === 'forgot' && (
            <form className="auth-form" onSubmit={handleForgotSubmit} noValidate>
              {forgotStep === 'email' && (
                <div className="auth-field">
                  <label htmlFor="auth-reset-email" className="auth-field-label">
                    Email аккаунта
                  </label>
                  <input
                    id="auth-reset-email"
                    type="email"
                    className="auth-input"
                    value={resetEmail}
                    autoComplete="email"
                    placeholder="viewer@example.com"
                    onChange={(e) => {
                      resetMessages();
                      setResetEmail(e.target.value);
                    }}
                  />
                </div>
              )}

              {forgotStep === 'code' && (
                <>
                  <div className="auth-field">
                    <div className="auth-field-row">
                      <label htmlFor="auth-reset-code" className="auth-field-label">
                        Код из письма (6 цифр)
                      </label>
                      <button
                        type="button"
                        className="auth-link-btn"
                        onClick={() => void handleResendCode()}
                        disabled={submitting}
                      >
                        Отправить код повторно
                      </button>
                    </div>
                    <input
                      id="auth-reset-code"
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      className="auth-input"
                      value={resetCode}
                      placeholder="012345"
                      onChange={(e) => {
                        resetMessages();
                        setResetCode(e.target.value.replace(/\D+/g, '').slice(0, 6));
                      }}
                    />
                  </div>
                  <button
                    type="button"
                    className="auth-link-btn auth-back-link"
                    onClick={() => {
                      resetMessages();
                      setForgotStep('email');
                    }}
                    disabled={submitting}
                  >
                    Изменить email ({resetEmail})
                  </button>
                </>
              )}

              {forgotStep === 'password' && (
                <>
                  <div className="auth-field">
                    <label htmlFor="auth-reset-new-password" className="auth-field-label">
                      Новый пароль (от 15 до 128 символов)
                    </label>
                    <input
                      id="auth-reset-new-password"
                      type="password"
                      className="auth-input"
                      value={newPassword}
                      minLength={15}
                      maxLength={128}
                      autoComplete="new-password"
                      placeholder="Минимум 15 символов"
                      onChange={(e) => {
                        resetMessages();
                        setNewPassword(e.target.value);
                      }}
                    />
                  </div>
                  <div className="auth-field">
                    <label htmlFor="auth-reset-confirm-password" className="auth-field-label">
                      Повторите новый пароль
                    </label>
                    <input
                      id="auth-reset-confirm-password"
                      type="password"
                      className="auth-input"
                      value={confirmNewPassword}
                      minLength={15}
                      maxLength={128}
                      autoComplete="new-password"
                      placeholder="Повторите новый пароль"
                      onChange={(e) => {
                        resetMessages();
                        setConfirmNewPassword(e.target.value);
                      }}
                    />
                  </div>
                </>
              )}

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <button type="submit" className="auth-submit-btn" disabled={submitting}>
                {submitting
                  ? 'Выполняем…'
                  : forgotStep === 'email'
                    ? 'Отправить код'
                    : forgotStep === 'code'
                      ? 'Проверить код'
                      : 'Сохранить новый пароль'}
              </button>
            </form>
          )}
        </div>
        <div className="auth-alternatives">
          {profiles.length > 0 && (
            <>
              <div className="auth-divider">
                <span>Быстрый вход</span>
              </div>

              <div className="auth-profiles-grid">
                {profiles.map((profile) => {
                  const count = profileCounts[profile.id] ?? 0;
                  return (
                    <button
                      key={profile.id}
                      type="button"
                      className="auth-profile-card"
                      disabled={submitting}
                      onClick={() => void handleSelectDemo(profile.id)}
                    >
                      <span
                        className="auth-profile-avatar"
                        style={{ backgroundColor: avatarBackground(profile.accent) }}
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
            </>
          )}

          <button
            type="button"
            className="auth-guest-btn"
            disabled={submitting}
            onClick={onContinueGuest}
          >
            <UserIcon />
            <span>Продолжить без входа</span>
          </button>
        </div>
      </main>
    </div>
  );
}
