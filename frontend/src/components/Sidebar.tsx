import { MODALITIES } from '../config/modalities';
import type { SearchDialog } from '../hooks/useDialogHistory';
import {
  AudioIcon,
  CloseIcon,
  ImageIcon,
  LinkIcon,
  PlusIcon,
  SearchIcon,
  TrashIcon,
  VideoIcon,
} from './Icons';
import './Sidebar.css';

interface SidebarProps {
  isOpen: boolean;
  dialogs: SearchDialog[];
  activeDialogId: string | null;
  onNewSearch: () => void;
  onSelectDialog: (dialog: SearchDialog) => void;
  onDeleteDialog: (dialogId: string) => void;
  onClearAll: () => void;
  onCloseMobile: () => void;
}

function ModalitySmallIcon({ modality }: { modality: SearchDialog['turns'][number]['modality'] }) {
  if (modality === 'link') return <LinkIcon />;
  if (modality === 'image') return <ImageIcon />;
  if (modality === 'audio') return <AudioIcon />;
  if (modality === 'video') return <VideoIcon />;
  return <SearchIcon />;
}

export function Sidebar({
  isOpen,
  dialogs,
  activeDialogId,
  onNewSearch,
  onSelectDialog,
  onDeleteDialog,
  onClearAll,
  onCloseMobile,
}: SidebarProps) {
  return (
    <>
      {isOpen && (
        <div
          className="sidebar-mobile-backdrop"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`ivi-sidebar ${isOpen ? 'ivi-sidebar--open' : 'ivi-sidebar--collapsed'}`}
        inert={!isOpen}
        aria-label="История поисковых диалогов"
      >
        <div className="sidebar-inner">
          <div className="sidebar-top">
            <button
              type="button"
              className="sidebar-new-btn"
              onClick={() => {
                onNewSearch();
                onCloseMobile();
              }}
            >
              <PlusIcon />
              <span>Новый поиск</span>
            </button>

            <button
              type="button"
              className="sidebar-mobile-close"
              aria-label="Свернуть панель истории"
              onClick={onCloseMobile}
            >
              <CloseIcon />
            </button>
          </div>

          <div className="sidebar-section-label">История запросов</div>

          <div className="sidebar-list" role="list">
            {dialogs.length === 0 ? (
              <div className="sidebar-empty">
                Ваши поисковые диалоги появятся здесь — можно в любой момент вернуться к
                найденным фильмам.
              </div>
            ) : (
              dialogs.map((dialog) => {
                const lastTurn = dialog.turns[dialog.turns.length - 1];
                const isActive = dialog.id === activeDialogId;
                const resultCount = lastTurn.response.items.length;

                return (
                  <div
                    key={dialog.id}
                    role="listitem"
                    className={`sidebar-item ${isActive ? 'sidebar-item--active' : ''}`}
                  >
                    <button
                      type="button"
                      className="sidebar-item-btn"
                      onClick={() => {
                        onSelectDialog(dialog);
                        onCloseMobile();
                      }}
                    >
                      <span className="sidebar-item-icon">
                        <ModalitySmallIcon modality={lastTurn.modality} />
                      </span>
                      <span className="sidebar-item-content">
                        <span className="sidebar-item-title">{dialog.title}</span>
                        <span className="sidebar-item-meta">
                          {MODALITIES[lastTurn.modality].shortLabel}
                          {dialog.turns.length > 1
                            ? ` · ${dialog.turns.length} шага`
                            : ''}
                          {resultCount > 0 ? ` · ${resultCount} найд.` : ''}
                        </span>
                      </span>
                    </button>

                    <button
                      type="button"
                      className="sidebar-item-del"
                      aria-label={`Удалить диалог «${dialog.title}»`}
                      title="Удалить диалог"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteDialog(dialog.id);
                      }}
                    >
                      <TrashIcon />
                    </button>
                  </div>
                );
              })
            )}
          </div>

          {dialogs.length > 0 && (
            <div className="sidebar-footer">
              <button
                type="button"
                className="sidebar-clear-btn"
                onClick={onClearAll}
              >
                <TrashIcon />
                <span>Очистить историю</span>
              </button>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
