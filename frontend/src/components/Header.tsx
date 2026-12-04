import { env } from '../config/env';
import { NAV_ITEMS } from '../config/navigation';
import { BellIcon, SearchIcon, SparkleIcon } from './Icons';
import './Header.css';

interface HeaderProps {
  onLogoClick: () => void;
  onFocusSearch: () => void;
  onOpenExpert: () => void;
}

export function Header({ onLogoClick, onFocusSearch, onOpenExpert }: HeaderProps) {
  return (
    <header className="ivi-header">
      <div className="ivi-container ivi-header-inner">
        <div className="ivi-header-left">
          <button
            type="button"
            className="ivi-logo"
            onClick={onLogoClick}
            aria-label="Иви AI Поиск — на главную"
          >
            иви
          </button>

          <nav className="ivi-nav-wrap" aria-label="Разделы Иви">
            <ul className="ivi-nav">
              {NAV_ITEMS.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`ivi-nav-link ${item.active ? 'ivi-nav-link--active' : ''}`}
                    onClick={item.active ? onFocusSearch : undefined}
                  >
                    {item.label}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <div className="ivi-header-right">
          {env.useMocks && (
            <span className="ivi-mock-badge" title="Локальный режим моков (VITE_USE_MOCKS=true)">
              MOCK
            </span>
          )}

          <button
            type="button"
            className="ivi-cta-gradient"
            onClick={onOpenExpert}
          >
            <SparkleIcon width={15} height={15} />
            <span>Иви AI Поиск</span>
          </button>

          <button
            type="button"
            className="ivi-header-search-btn"
            onClick={onFocusSearch}
          >
            <SearchIcon />
            <span>Поиск</span>
          </button>

          <button
            type="button"
            className="ivi-icon-btn"
            aria-label="Уведомления"
            title="Уведомления"
          >
            <BellIcon />
          </button>

          <div className="ivi-avatar" title="Профиль Иви" aria-label="Профиль">
            К
          </div>
        </div>
      </div>
    </header>
  );
}
