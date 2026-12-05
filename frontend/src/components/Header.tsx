import { useEffect, useRef, useState } from 'react';
import type { DemoProfile } from '../api/types';
import type { ThemeMode } from '../hooks/useTheme';
import {
  HistoryIcon,
  LogOutIcon,
  MoonIcon,
  PanelLeftIcon,
  SunIcon,
  UserIcon,
} from './Icons';
import { TeamBadge } from './TeamBadge';
import './Header.css';

interface HeaderProps {
  isSidebarOpen: boolean;
  theme: ThemeMode;
  activeProfile: DemoProfile | null;
  watchedCount: number;
  onToggleSidebar: () => void;
  onToggleTheme: () => void;
  onOpenWatchHistory: () => void;
  onLogout: () => void;
  onOpenAuth: () => void;
}

export function Header({
  isSidebarOpen,
  theme,
  activeProfile,
  watchedCount,
  onToggleSidebar,
  onToggleTheme,
  onOpenWatchHistory,
  onLogout,
  onOpenAuth,
}: HeaderProps) {
  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (profileOpen && profileRef.current && !profileRef.current.contains(target)) {
        setProfileOpen(false);
      }
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setProfileOpen(false);
      }
    };

    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [profileOpen]);

  return (
    <header className="ivi-header">
      <div className="ivi-container ivi-header-inner">
        <div className="ivi-header-left">
          <button
            type="button"
            className={`ivi-icon-btn ${isSidebarOpen ? 'ivi-icon-btn--active' : ''}`}
            onClick={onToggleSidebar}
            aria-label={isSidebarOpen ? 'Свернуть историю запросов' : 'Открыть историю запросов'}
            aria-expanded={isSidebarOpen}
            title={isSidebarOpen ? 'Свернуть боковую панель' : 'Открыть боковую панель'}
          >
            <PanelLeftIcon />
          </button>

          <button
            type="button"
            className="ivi-icon-btn ivi-theme-btn"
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

          <TeamBadge />
        </div>

        <div className="ivi-header-right">
          {activeProfile ? (
            <div className="ivi-popover-anchor" ref={profileRef}>
              <button
                type="button"
                className="ivi-avatar-btn"
                style={{ background: activeProfile.accent }}
                aria-label={`Профиль ${activeProfile.name}`}
                aria-expanded={profileOpen}
                title={`Профиль: ${activeProfile.name}`}
                onClick={() => {
                  setProfileOpen((prev) => !prev);
                }}
              >
                {activeProfile.initial}
              </button>

              {profileOpen && (
                <div
                  className="ivi-dropdown ivi-profile-dropdown"
                  role="menu"
                  aria-label="Меню профиля"
                >
                  <div className="ivi-profile-current">
                    <span
                      className="ivi-profile-badge"
                      style={{ background: activeProfile.accent }}
                      aria-hidden="true"
                    >
                      {activeProfile.initial}
                    </span>
                    <div className="ivi-profile-current-meta">
                      <div className="ivi-profile-current-name">{activeProfile.name}</div>
                      <div className="ivi-profile-current-sub">
                        Просмотрено: {watchedCount}
                      </div>
                    </div>
                  </div>


                  <div className="ivi-dropdown-divider" />

                  <button
                    type="button"
                    role="menuitem"
                    className="ivi-menu-action"
                    onClick={() => {
                      setProfileOpen(false);
                      onOpenWatchHistory();
                    }}
                  >
                    <HistoryIcon />
                    <span>История просмотров</span>
                    <span className="ivi-menu-count">{watchedCount}</span>
                  </button>

                  <button
                    type="button"
                    role="menuitem"
                    className="ivi-menu-action ivi-menu-action--danger"
                    onClick={() => {
                      setProfileOpen(false);
                      onLogout();
                    }}
                  >
                    <LogOutIcon />
                    <span>Выйти</span>
                  </button>
                </div>
              )}
            </div>
          ) : (
            <button
              type="button"
              className="ivi-login-btn"
              onClick={onOpenAuth}
            >
              <UserIcon />
              <span>Войти</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
