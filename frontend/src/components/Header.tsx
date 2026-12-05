import { useEffect, useRef, useState } from 'react';
import type { DemoProfile } from '../api/types';
import type { ThemeMode } from '../hooks/useTheme';
import {
  CheckIcon,
  HistoryIcon,
  LogOutIcon,
  MoonIcon,
  PanelLeftIcon,
  PanelRightIcon,
  SunIcon,
  UserIcon,
} from './Icons';
import { TeamBadge } from './TeamBadge';
import './Header.css';

interface HeaderProps {
  isSidebarOpen: boolean;
  hasPipeline: boolean;
  isPipelineOpen: boolean;
  theme: ThemeMode;
  activeProfile: DemoProfile | null;
  profiles: DemoProfile[];
  profileCounts: Record<string, number>;
  watchedCount: number;
  onToggleSidebar: () => void;
  onTogglePipeline: () => void;
  onToggleTheme: () => void;
  onSwitchProfile: (profileId: string) => void;
  onOpenWatchHistory: () => void;
  onLogout: () => void;
  onOpenAuth: () => void;
}

export function Header({
  isSidebarOpen,
  hasPipeline,
  isPipelineOpen,
  theme,
  activeProfile,
  profiles,
  profileCounts,
  watchedCount,
  onToggleSidebar,
  onTogglePipeline,
  onToggleTheme,
  onSwitchProfile,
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

                  {profiles.length > 1 && (
                    <>
                      <div className="ivi-dropdown-divider" />

                      <div className="ivi-profile-switch-label">Профили</div>
                      <div className="ivi-profile-switch-list">
                        {profiles.map((p) => {
                          const isCurrent = p.id === activeProfile.id;
                          const count = isCurrent ? watchedCount : (profileCounts[p.id] ?? 0);
                          return (
                            <button
                              key={p.id}
                              type="button"
                              role="menuitem"
                              className={`ivi-profile-switch-btn ${
                                isCurrent ? 'ivi-profile-switch-btn--active' : ''
                              }`}
                              onClick={() => {
                                onSwitchProfile(p.id);
                                setProfileOpen(false);
                              }}
                            >
                              <span
                                className="ivi-profile-mini-dot"
                                style={{ background: p.accent }}
                              >
                                {p.initial}
                              </span>
                              <span className="ivi-profile-switch-text">
                                <span>{p.name}</span>
                                <span className="ivi-profile-switch-count">{count} в истории</span>
                              </span>
                              {isCurrent && <CheckIcon className="ivi-profile-check" />}
                            </button>
                          );
                        })}
                      </div>
                    </>
                  )}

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

          {hasPipeline && (
            <button
              type="button"
              className={`ivi-icon-btn ${isPipelineOpen ? 'ivi-icon-btn--active' : ''}`}
              onClick={onTogglePipeline}
              aria-label={isPipelineOpen ? 'Свернуть ход поиска' : 'Открыть ход поиска'}
              aria-expanded={isPipelineOpen}
              title={isPipelineOpen ? 'Свернуть ход поиска' : 'Открыть ход поиска'}
            >
              <PanelRightIcon />
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
