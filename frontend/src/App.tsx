import { useCallback, useEffect, useRef, useState } from 'react';
import type { Modality, SearchInput } from './api/types';
import { AuthScreen } from './components/AuthScreen';
import { Clarification } from './components/Clarification';
import { EmptyState } from './components/EmptyState';
import { ErrorState } from './components/ErrorState';
import { ExpertPanel } from './components/ExpertPanel';
import { Header } from './components/Header';
import { AlertIcon, ChevronRightIcon } from './components/Icons';
import { InputPipeline } from './components/InputPipeline';
import { Interpretation } from './components/Interpretation';
import { PosterCard } from './components/PosterCard';
import { SearchPanel } from './components/SearchPanel';
import { Sidebar } from './components/Sidebar';
import { Skeletons } from './components/Skeletons';
import { TopCard } from './components/TopCard';
import { UnverifiedSection } from './components/UnverifiedSection';
import { WatchHistoryModal } from './components/WatchHistoryModal';
import { pickNextGreeting } from './config/greetings';
import { useDialogHistory, type SearchDialog } from './hooks/useDialogHistory';
import { useProfile } from './hooks/useProfile';
import { useSearch } from './hooks/useSearch';
import { useTheme } from './hooks/useTheme';
import { itemKey } from './utils/keys';
import './App.css';

export default function App() {
  const inputRef = useRef<HTMLInputElement>(null!);
  const [query, setQuery] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [linkUrl, setLinkUrl] = useState<string | null>(null);
  const [greeting, setGreeting] = useState<string>(() => pickNextGreeting());
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [isExpertOpen, setIsExpertOpen] = useState(false);
  const [isWatchHistoryOpen, setIsWatchHistoryOpen] = useState(false);

  const { theme, toggleTheme } = useTheme();
  const profile = useProfile();
  const dialogs = useDialogHistory();
  const search = useSearch();

  const focusSearch = useCallback(() => {
    inputRef.current?.focus();
  }, []);

  const executeSearch = useCallback(
    async (
      rawInput: Omit<SearchInput, 'watchedKeys' | 'hasProfile'>,
      options?: { appendToActive?: boolean; watchedOverride?: string[] },
    ) => {
      const effectiveWatched = options?.watchedOverride ?? profile.watchedKeys;
      const fullInput: SearchInput = {
        ...rawInput,
        watchedKeys: effectiveWatched,
        hasProfile: Boolean(profile.activeProfile),
      };
      const result = await search.run(fullInput);
      if (result) {
        dialogs.recordSearchTurn(
          {
            query: result.query || rawInput.query,
            modality: rawInput.modality,
            linkUrl: rawInput.linkUrl ?? null,
            response: result,
          },
          { appendToActive: options?.appendToActive },
        );
      }
    },
    [dialogs, profile.activeProfile, profile.watchedKeys, search],
  );

  const handleSubmit = useCallback(
    (input: SearchInput) => {
      void executeSearch(input);
    },
    [executeSearch],
  );

  const handleNewSearch = useCallback(() => {
    setQuery('');
    setFile(null);
    setLinkUrl(null);
    setGreeting((prev) => pickNextGreeting(prev));
    dialogs.clearActiveDialog();
    search.reset();
    focusSearch();
  }, [dialogs, focusSearch, search]);

  const handleSelectDialog = useCallback(
    (dialog: SearchDialog) => {
      const lastTurn = dialog.turns[dialog.turns.length - 1];
      if (!lastTurn) return;
      dialogs.selectDialog(dialog.id);
      setQuery(lastTurn.query);
      setFile(null);
      setLinkUrl(lastTurn.linkUrl ?? null);
      search.restore(
        {
          modality: lastTurn.modality,
          query: lastTurn.query,
          file: null,
          linkUrl: lastTurn.linkUrl ?? null,
          watchedKeys: profile.watchedKeys,
          hasProfile: Boolean(profile.activeProfile),
        },
        lastTurn.response,
      );
    },
    [dialogs, profile.activeProfile, profile.watchedKeys, search],
  );

  const handleSelectExample = useCallback(
    (exampleQuery: string) => {
      setQuery(exampleQuery);
      setFile(null);
      setLinkUrl(null);
      void executeSearch({
        modality: 'text',
        query: exampleQuery,
        file: null,
        linkUrl: null,
      });
    },
    [executeSearch],
  );

  const handleClarification = useCallback(
    (nextQuery: string) => {
      setQuery(nextQuery);
      void executeSearch(
        {
          modality: search.input?.modality ?? 'text',
          query: nextQuery,
          file: search.input?.file ?? null,
          linkUrl: search.input?.linkUrl ?? null,
        },
        { appendToActive: true },
      );
    },
    [executeSearch, search.input],
  );

  // Re-run active search when profile or watch history changes so thematic filtering updates immediately
  const prevWatchedSignatureRef = useRef<string>('');
  const watchedSignature = `${profile.activeProfile?.id ?? 'guest'}:${profile.watchedKeys.join(',')}`;

  useEffect(() => {
    if (prevWatchedSignatureRef.current === watchedSignature) return;
    const isInitial = prevWatchedSignatureRef.current === '';
    prevWatchedSignatureRef.current = watchedSignature;
    if (isInitial) return;

    if (search.status === 'success' && search.input) {
      void search.run({
        ...search.input,
        watchedKeys: profile.watchedKeys,
        hasProfile: Boolean(profile.activeProfile),
      });
    }
  }, [profile.activeProfile, profile.watchedKeys, search, watchedSignature]);

  if (profile.authMode === 'auth_screen') {
    return (
      <AuthScreen
        profiles={profile.profiles}
        profileCounts={profile.profileCounts}
        theme={theme}
        onToggleTheme={toggleTheme}
        onSelectProfile={profile.loginAs}
        onLoginWithCredentials={profile.loginWithCredentials}
        onContinueGuest={profile.continueAsGuest}
      />
    );
  }

  const data = search.data;
  const isLoading = search.status === 'loading';
  const loadingModality: Modality | null =
    isLoading && search.input ? search.input.modality : null;

  const activeItems = data?.items ?? [];
  const topItems = activeItems.slice(0, 3);
  const moreItems = activeItems.slice(3);
  const unverifiedItems = data?.unverified_items ?? [];
  const showEmpty =
    search.status === 'success' &&
    data !== null &&
    activeItems.length === 0 &&
    unverifiedItems.length === 0;

  const validationError =
    search.status === 'error' && search.error?.kind === 'validation'
      ? search.error.message
      : null;

  return (
    <div className="app-layout">
      <Sidebar
        isOpen={isSidebarOpen}
        dialogs={dialogs.dialogs}
        activeDialogId={dialogs.activeDialogId}
        onNewSearch={handleNewSearch}
        onSelectDialog={handleSelectDialog}
        onDeleteDialog={dialogs.deleteDialog}
        onClearAll={dialogs.clearAllDialogs}
        onCloseMobile={() => setIsSidebarOpen(false)}
      />

      <div className="app-content">
        <Header
          isSidebarOpen={isSidebarOpen}
          theme={theme}
          activeProfile={profile.activeProfile}
          profiles={profile.profiles}
          profileCounts={profile.profileCounts}
          watchedCount={profile.watchedItems.length}
          notifications={profile.notifications}
          unreadCount={profile.unreadCount}
          onToggleSidebar={() => setIsSidebarOpen((prev) => !prev)}
          onToggleTheme={toggleTheme}
          onMarkNotificationsRead={profile.markAllRead}
          onSwitchProfile={profile.switchProfile}
          onOpenWatchHistory={() => setIsWatchHistoryOpen(true)}
          onLogout={profile.logout}
          onOpenAuth={profile.openAuthScreen}
        />

        <main className="app-main">
          <SearchPanel
            inputRef={inputRef}
            greeting={greeting}
            query={query}
            file={file}
            linkUrl={linkUrl}
            activeQuery={search.input?.query ?? null}
            isLoading={isLoading}
            validationError={validationError}
            onQueryChange={setQuery}
            onFileChange={setFile}
            onLinkChange={setLinkUrl}
            onSubmit={handleSubmit}
          />

          {isLoading && (
            <>
              <InputPipeline analysis={null} loadingModality={loadingModality} />
              <Skeletons />
            </>
          )}

          {search.status === 'error' &&
            search.error &&
            search.error.kind !== 'validation' && (
              <ErrorState error={search.error} onRetry={search.retry} />
            )}

          {!isLoading && data && (
            <>
              {data.trace.watch_history_status === 'unavailable' && (
                <div className="ivi-container">
                  <div className="history-warning-banner" role="status">
                    <AlertIcon />
                    <span>
                      Не удалось учесть историю просмотров — показана базовая выдача.
                    </span>
                  </div>
                </div>
              )}

              <InputPipeline
                analysis={data.input_analysis}
                loadingModality={null}
              />

              <Interpretation interpretation={data.interpretation} />

              {data.clarification && (
                <Clarification
                  clarification={data.clarification}
                  originalQuery={data.query}
                  isLoading={isLoading}
                  onSelectClarification={handleClarification}
                />
              )}

              {showEmpty && (
                <EmptyState
                  emptyReason={data.empty_reason}
                  onSelectExample={handleSelectExample}
                />
              )}

              {activeItems.length > 0 && (
                <section className="ivi-container results-section" aria-label="Результаты поиска">
                  <div className="ivi-section-heading">
                    <h2 className="ivi-section-title">
                      <span>Лучшие совпадения</span>
                      <ChevronRightIcon
                        width={20}
                        height={20}
                        className="ivi-section-chevron"
                      />
                    </h2>
                    <span className="ivi-section-count">
                      {activeItems.length} в выдаче
                    </span>
                  </div>

                  <div className="top3-grid">
                    {topItems.map((item) => (
                      <TopCard key={itemKey(item)} item={item} />
                    ))}
                  </div>

                  {moreItems.length > 0 && (
                    <>
                      <div className="ivi-section-heading">
                        <h2 className="ivi-section-title">
                          <span>Ещё по запросу</span>
                          <ChevronRightIcon
                            width={20}
                            height={20}
                            className="ivi-section-chevron"
                          />
                        </h2>
                        <span className="ivi-section-count">{moreItems.length}</span>
                      </div>

                      <div className="more-grid">
                        {moreItems.map((item) => (
                          <PosterCard key={itemKey(item)} item={item} />
                        ))}
                      </div>
                    </>
                  )}
                </section>
              )}

              <UnverifiedSection
                items={unverifiedItems}
                noConfirmedItems={activeItems.length === 0}
              />
            </>
          )}
        </main>
      </div>

      <ExpertPanel
        isOpen={isExpertOpen}
        data={data}
        onOpen={() => setIsExpertOpen(true)}
        onClose={() => setIsExpertOpen(false)}
      />

      <WatchHistoryModal
        isOpen={isWatchHistoryOpen}
        profile={profile.activeProfile}
        items={profile.watchedItems}
        onClose={() => setIsWatchHistoryOpen(false)}
        onAdd={profile.addWatched}
        onRemove={profile.removeWatched}
      />
    </div>
  );
}
